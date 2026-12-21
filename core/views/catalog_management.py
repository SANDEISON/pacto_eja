from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.db.models.deletion import ProtectedError
from django.forms import modelform_factory
from django.http import Http404, HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.cache import patch_cache_control
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from ..access_profiles import can_change_educator_groups, can_reset_educator_password, default_educator_group
from ..forms import ProgramacaoSalaInlineForm, SalaProgramacaoFormSet
from ..forms.user_name_choice_field import UserNameChoiceField, EquipeUserChoiceField
from ..models import (
    Atividade,
    EquipeEvento,
    FuncaoEquipe,
    Cidade,
    CorRaca,
    CursoCertificado,
    Educador,
    EducadorGenero,
    EixoProposta,
    Escola,
    Estado,
    Modalidade,
    Nivel,
    ProgramacaoSala,
    Sala,
    Situacao,
    TematicaSala,
    TipoEvento,
)
from .management_permission_mixin import ManagementPermissionMixin
from .searchable_list_mixin import SearchableListMixin


class SearchableUserChoiceField(forms.ModelChoiceField):
    """Identifica usuários por nome, login e e-mail no seletor pesquisável."""

    def label_from_instance(self, usuario):
        identificadores = (
            usuario.get_full_name().strip(),
            usuario.get_username(),
            usuario.email,
        )
        return " — ".join(dict.fromkeys(valor for valor in identificadores if valor))


CATALOGS = {
    "funcoes-equipe": {
        "model": FuncaoEquipe, "title": "Funções da equipe", "singular": "função da equipe",
        "fields": ("nome", "descricao", "ativo"), "search_fields": ("nome", "descricao"),
        "columns": (("Nome", "nome"), ("Responsabilidades", "descricao"), ("Situação", "situacao")),
        "list_url_name": "team_role_list",
    },
    "equipes-eventos": {
        "model": EquipeEvento, "title": "Equipes dos eventos", "singular": "membro da equipe",
        "fields": ("atividade", "usuario", "funcao", "instituicao", "telefone", "status", "observacoes"),
        "search_fields": ("atividade__titulo", "usuario__first_name", "usuario__last_name", "usuario__email", "usuario__educador__nome_completo", "funcao__nome", "instituicao"),
        "columns": (("Evento", "atividade"), ("Pessoa", "nome"), ("Função", "funcao"), ("Instituição", "instituicao"), ("Contato", "telefone_contato"), ("Status", "get_status_display")),
        "select_related": ("atividade", "usuario__educador", "funcao"),
        "list_url_name": "event_team_list",
    },
    "cidades": {
        "model": Cidade,
        "title": "Cidades",
        "singular": "cidade",
        "fields": ("codigo_ibge", "estado", "nome_cidade"),
        "search_fields": ("nome_cidade", "estado__nome_estado", "estado__sigla", "codigo_ibge"),
        "columns": (("Código IBGE", "codigo_ibge"), ("Cidade", "nome_cidade"), ("Estado", "estado")),
        "select_related": ("estado",),
        "list_url_name": "city_list",
    },
    "cores-racas": {
        "model": CorRaca,
        "title": "Cores/raças",
        "singular": "cor/raça",
        "fields": ("nome",),
        "search_fields": ("nome",),
        "columns": (("ID", "pk"), ("Nome", "nome")),
        "list_url_name": "race_color_list",
    },
    "cursos-certificados": {
        "model": CursoCertificado,
        "title": "Cursos para certificados",
        "singular": "curso para certificado",
        "fields": ("nome",),
        "search_fields": ("nome",),
        "columns": (("ID", "pk"), ("Curso", "nome")),
        "list_url_name": "certificate_course_list",
    },
    "generos-educadores": {
        "model": EducadorGenero,
        "title": "Gêneros",
        "singular": "gênero do educador",
        "fields": ("codigo", "nome"),
        "search_fields": ("codigo", "nome"),
        "columns": (("ID", "pk"), ("Nome", "nome"), ("Código", "codigo")),
        "list_url_name": "educator_gender_list",
    },
    "cadastros-educadores": {
        "model": Educador,
        "title": "Educadores",
        "singular": "educador",
        "fields": ("usuario", "nome_completo", "nome_social", "cpf", "data_nascimento", "genero", "telefone", "estado_civil", "cor_raca"),
        "search_fields": ("nome_completo", "nome_social", "cpf", "usuario__username", "usuario__email"),
        "columns": (("Nome", "nome_completo"), ("Usuário", "usuario"), ("CPF", "cpf"), ("Gênero", "genero")),
        "select_related": ("usuario", "genero", "estado_civil", "cor_raca"),
        "list_url_name": "educator_model_list",
        "allow_add": False,
    },
    "escolas": {
        "model": Escola,
        "title": "Escolas",
        "singular": "escola",
        "fields": ("id_escola", "nome", "id_municipio", "sigla_uf", "restricao_atendimento", "localizacao", "localidade_diferenciada", "categoria_administrativa", "endereco", "telefone", "dependencia_administrativa", "categoria_privada", "etapas_modalidades_oferecidas"),
        "search_fields": ("id_escola", "nome", "id_municipio", "sigla_uf", "endereco"),
        "columns": (("ID", "id_escola"), ("Escola", "nome"), ("Município", "id_municipio"), ("UF", "sigla_uf"), ("Localização", "localizacao")),
        "list_url_name": "school_list",
    },
    "estados": {
        "model": Estado,
        "title": "Estados",
        "singular": "estado",
        "fields": ("nome_estado", "sigla"),
        "search_fields": ("nome_estado", "sigla"),
        "columns": (("ID", "pk"), ("Estado", "nome_estado"), ("Sigla", "sigla")),
        "list_url_name": "state_list",
    },
    "eixos-proposta": {
        "model": EixoProposta,
        "title": "Eixos da proposta",
        "singular": "eixo da proposta",
        "fields": ("nome", "descricao", "link_acesso"),
        "search_fields": ("nome", "descricao", "link_acesso"),
        "columns": (("Nome", "nome"), ("Descrição", "descricao"), ("Link de acesso", "link_acesso")),
        "list_url_name": "proposal_axis_list",
    },
    "niveis": {
        "model": Nivel,
        "title": "Níveis",
        "singular": "nível",
        "fields": ("codigo", "nome"),
        "search_fields": ("codigo", "nome"),
        "columns": (("ID", "pk"), ("Nome", "nome"), ("Código", "codigo")),
        "list_url_name": "level_list",
    },
    "tipos-evento": {
        "model": TipoEvento,
        "title": "Tipos de evento",
        "singular": "tipo de evento",
        "fields": ("codigo", "nome"),
        "search_fields": ("codigo", "nome"),
        "columns": (("ID", "pk"), ("Nome", "nome"), ("Código", "codigo")),
        "list_url_name": "event_type_list",
    },
    "modalidades": {
        "model": Modalidade,
        "title": "Modalidades",
        "singular": "modalidade",
        "fields": ("codigo", "nome"),
        "search_fields": ("codigo", "nome"),
        "columns": (("ID", "pk"), ("Nome", "nome"), ("Código", "codigo")),
        "list_url_name": "modality_list",
    },
    "situacoes": {
        "model": Situacao,
        "title": "Situações",
        "singular": "situação",
        "fields": ("codigo", "nome"),
        "search_fields": ("codigo", "nome"),
        "columns": (("ID", "pk"), ("Nome", "nome"), ("Código", "codigo")),
        "list_url_name": "situation_list",
    },
    "salas": {
        "model": Sala,
        "title": "Salas",
        "singular": "sala",
        "fields": ("nome",),
        "search_fields": ("nome",),
        "columns": (("ID", "pk"), ("Sala", "nome")),
        "list_url_name": "room_list",
    },
    "programacoes-salas": {
        "model": ProgramacaoSala,
        "title": "Programações das salas",
        "singular": "programação da sala",
        "fields": (
            "sala",
            "data",
            "hora_inicio",
            "hora_fim",
            "turno",
            "modalidade",
            "link",
            "responsavel",
            "mediador",
            "tematica",
            "descricao",
            "quantidade_max_participantes",
        ),
        "search_fields": (
            "sala__nome",
            "mediador",
            "tematica__nome",
            "tematica__mediador__username",
            "tematica__mediador__email",
            "tematica__mediador__first_name",
            "tematica__mediador__last_name",
            "descricao",
        ),
        "columns": (
            ("Sala", "sala"),
            ("Data", "data"),
            ("Início", "hora_inicio"),
            ("Fim", "hora_fim"),
            ("Turno", "get_turno_display"),
            ("Modalidade", "get_modalidade_display"),
            ("Link", "link"),
            ("Responsável pela frequência", "responsavel"),
            ("Mediador", "mediador"),
            ("Temática", "tematica"),
            ("Vagas", "quantidade_max_participantes"),
        ),
        "select_related": ("sala", "responsavel", "tematica", "tematica__mediador"),
        "list_url_name": "room_schedule_list",
    },
    "tematicas-salas": {
        "model": TematicaSala,
        "title": "Temáticas das salas",
        "singular": "temática da sala",
        "fields": ("nome", "mediador"),
        "search_fields": (
            "nome",
            "mediador__username",
            "mediador__email",
            "mediador__first_name",
            "mediador__last_name",
        ),
        "columns": (("Temática", "nome"), ("Mediador", "mediador")),
        "select_related": ("mediador",),
        "list_url_name": "room_theme_list",
    },
}


def resolve_attr(registro, caminho_atributo):
    """Resolve acessos como ``estado__sigla`` para montar tabelas genéricas."""
    valor_atual = registro
    for atributo in caminho_atributo.split("__"):
        valor_atual = getattr(valor_atual, atributo, None)
        if valor_atual is None:
            return "—"
        if callable(valor_atual):
            valor_atual = valor_atual()
    return valor_atual if valor_atual not in (None, "") else "—"


def bootstrap_widget_class(widget):
    """Retorna a classe Bootstrap adequada ao tipo de widget do Django."""
    input_type = getattr(widget, "input_type", "")
    if input_type == "checkbox":
        return "form-check-input"
    if input_type == "select":
        return "form-select"
    return "form-control"


class CatalogMixin(ManagementPermissionMixin):
    """Seleciona a definição do catálogo e deriva sua permissão de acesso."""
    catalog_key = None
    action = "view"

    def setup(self, request, *args, **kwargs):
        """Valida a chave recebida na URL e configura o model correspondente."""
        super().setup(request, *args, **kwargs)
        self.catalog_key = self.catalog_key or kwargs.get("catalog_key")
        try:
            self.catalog = CATALOGS[self.catalog_key]
        except KeyError as error:
            raise Http404("Cadastro administrativo não encontrado.") from error
        self.model = self.catalog["model"]

    def get_permission_required(self):
        """Monta o codename esperado pelo sistema de permissões do Django."""
        return (f"{self.model._meta.app_label}.{self.action}_{self.model._meta.model_name}",)

    def has_permission(self):
        """Aceita visualização para quem possui permissão de leitura ou alteração."""
        if self.action == "view":
            opts = self.model._meta
            return self.request.user.has_perm(
                f"{opts.app_label}.view_{opts.model_name}"
            ) or self.request.user.has_perm(f"{opts.app_label}.change_{opts.model_name}")
        return super().has_permission()

    def get_context_data(self, **kwargs):
        """Disponibiliza a configuração do catálogo para todos os templates."""
        context = super().get_context_data(**kwargs)
        context.update(
            catalog=self.catalog,
            catalog_key=self.catalog_key,
            list_url_name=self.catalog["list_url_name"],
        )
        return context


class CatalogListView(CatalogMixin, SearchableListMixin, ListView):
    """Renderiza qualquer catálogo configurado como uma tabela pesquisável."""
    action = "view"
    template_name = "management/catalog_list.html"
    context_object_name = "objects"
    paginate_by = 20

    def get_queryset(self):
        """Aplica busca e carrega relacionamentos usados nas colunas da tabela."""
        self.search_fields = self.catalog["search_fields"]
        queryset = super().get_queryset()
        if self.model is TipoEvento:
            queryset = queryset.annotate(em_uso=Exists(Atividade.objects.filter(tipo_id=OuterRef("codigo"))))
        if self.model is FuncaoEquipe:
            queryset = queryset.annotate(em_uso=Exists(EquipeEvento.objects.filter(funcao_id=OuterRef("pk"))))
        if self.catalog.get("select_related"):
            queryset = queryset.select_related(*self.catalog["select_related"])
        if self.catalog_key == "cadastros-educadores":
            queryset = queryset.prefetch_related("usuario__groups")
        return queryset

    def get_context_data(self, **kwargs):
        """Transforma os registros nas linhas da tabela e calcula as ações permitidas."""
        context = super().get_context_data(**kwargs)
        context["table_columns"] = [label for label, _ in self.catalog["columns"]]
        context["table_rows"] = [
            {
                "object": registro,
                "delete_blocked": self.model in (TipoEvento, FuncaoEquipe) and registro.em_uso,
                "delete_blocked_reason": "Não é possível excluir: este cadastro está em uso.",
                "cells": [
                    resolve_attr(registro, caminho_atributo)
                    for _, caminho_atributo in self.catalog["columns"]
                ],
            }
            for registro in context["objects"]
        ]
        if self.catalog_key == "cadastros-educadores":
            context["table_columns"].append("Perfis de acesso")
            if self.request.user.has_perm("core.change_educador"):
                eventos = list(
                    Atividade.eventos_para_redefinicao()
                    .values("pk", "titulo", "data_inicio", "ativo", "senha_padrao_evento", "senha_padrao_evento_criptografada", tem_senha=~Q(senha_padrao_evento=""))
                    .order_by("-data_inicio", "titulo")
                )
                senhas = {}
                for evento in eventos:
                    atividade = Atividade(
                        senha_padrao_evento=evento.pop("senha_padrao_evento"),
                        senha_padrao_evento_criptografada=evento.pop("senha_padrao_evento_criptografada"),
                    )
                    if evento["tem_senha"]:
                        senhas[str(evento["pk"])] = atividade.senha_padrao_evento_visivel
                context["senhas_eventos"] = senhas
                context["eventos_senha"] = eventos
                context["pode_redefinir"] = any(evento["tem_senha"] for evento in eventos)
            access_options = None
            for row in context["table_rows"]:
                usuario = row["object"].usuario
                groups = list(usuario.groups.all())
                row["can_reset_password"] = (
                    self.request.user.has_perm("core.change_educador")
                    and can_reset_educator_password(self.request.user, usuario)
                )
                row["access_profiles"] = sorted(group.name for group in groups)
                if can_change_educator_groups(self.request.user, usuario):
                    if access_options is None:
                        access_options = list(Group.objects.order_by("name"))
                    row["access_options"] = access_options
                    row["access_profile_ids"] = {group.pk for group in groups}
        opts = self.model._meta
        context.update(
            can_add=self.catalog.get("allow_add", True) and self.request.user.has_perm(f"{opts.app_label}.add_{opts.model_name}"),
            can_change=self.request.user.has_perm(f"{opts.app_label}.change_{opts.model_name}"),
            can_delete=self.request.user.has_perm(f"{opts.app_label}.delete_{opts.model_name}"),
        )
        return context

    def render_to_response(self, context, **response_kwargs):
        response = super().render_to_response(context, **response_kwargs)
        if self.catalog_key == "cadastros-educadores":
            patch_cache_control(response, private=True, no_store=True)
        return response

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        if self.catalog_key != "cadastros-educadores":
            return self.http_method_not_allowed(request, *args, **kwargs)
        if not request.user.has_perms(("core.change_educador", "auth.change_user")):
            raise PermissionDenied

        selected = request.POST.get("selected")
        if selected not in ("0", "1"):
            return HttpResponseBadRequest("Seleção de perfil inválida.")
        try:
            educator_id = int(request.POST.get("educator", ""))
            group_id = int(request.POST.get("group", ""))
        except ValueError:
            return HttpResponseBadRequest("Educador ou perfil inválido.")

        educator = get_object_or_404(Educador, pk=educator_id)
        usuario = get_object_or_404(
            get_user_model().objects.select_for_update(), pk=educator.usuario_id
        )
        if not can_change_educator_groups(request.user, usuario):
            raise PermissionDenied
        group = get_object_or_404(Group, pk=group_id)
        if selected == "1":
            usuario.groups.add(group)
        else:
            usuario.groups.remove(group)
            if not (usuario.is_staff or usuario.is_superuser) and not usuario.groups.exists():
                usuario.groups.add(*default_educator_group())

        messages.success(request, "Perfis de acesso atualizados.")
        return HttpResponseRedirect(reverse("educator_model_list", query=request.GET))


class CatalogFormMixin(CatalogMixin):
    """Cria formulários de catálogo e aplica os estilos comuns do projeto."""
    template_name = "management/catalog_form.html"

    def get_form_class(self):
        """Cria o ModelForm a partir dos campos declarados no catálogo."""
        widgets = None
        if self.model is ProgramacaoSala:
            widgets = ProgramacaoSalaInlineForm.Meta.widgets
        return modelform_factory(self.model, fields=self.catalog["fields"], widgets=widgets)

    def get_form(self, form_class=None):
        """Ajusta widgets e protege o identificador imutável de escolas."""
        form = super().get_form(form_class)
        if self.model is EquipeEvento:
            original = form.fields["usuario"]
            form.fields["usuario"] = EquipeUserChoiceField(
                queryset=get_user_model().objects.select_related("educador").order_by("first_name", "last_name", "pk"),
                label=original.label, empty_label="Selecione uma pessoa",
                widget=forms.Select(attrs={"data-searchable-user-select": "", "data-search-placeholder": "Buscar pessoa pelo nome ou e-mail"}),
            )
            form.fields["funcao"].queryset = FuncaoEquipe.objects.filter(Q(ativo=True) | Q(pk=self.instance_funcao_id()))
            if self.request.method == "GET" and not self.object:
                atividade_id = self.request.GET.get("atividade", "")
                if atividade_id.isdigit():
                    form.initial["atividade"] = atividade_id
        if self.model is ProgramacaoSala:
            original = form.fields["responsavel"]
            form.fields["responsavel"] = UserNameChoiceField(
                queryset=original.queryset.order_by("first_name", "last_name", "pk"),
                label=original.label,
                required=original.required,
                help_text=original.help_text,
                empty_label="Selecione um responsável",
                widget=forms.Select(attrs={
                    "data-searchable-user-select": "",
                    "data-search-placeholder": "Buscar responsável pelo nome",
                }),
            )
        if self.model is TematicaSala:
            campo_original = form.fields["mediador"]
            form.fields["mediador"] = SearchableUserChoiceField(
                label=campo_original.label,
                queryset=get_user_model().objects.order_by(
                    "first_name", "last_name", "username"
                ),
                required=campo_original.required,
                empty_label="Selecione um usuário",
                help_text=(
                    "Pesquise pelo nome, sobrenome, usuário ou e-mail do mediador."
                ),
                widget=forms.Select(
                    attrs={
                        "data-searchable-user-select": "",
                        "data-search-placeholder": "Buscar mediador",
                    }
                ),
            )
        if self.model is Educador and not self.request.user.has_perm("auth.change_user"):
            form.fields.pop("usuario", None)
        for field in form.fields.values():
            widget = field.widget
            css_class = bootstrap_widget_class(widget)
            widget.attrs["class"] = f'{widget.attrs.get("class", "")} {css_class}'.strip()
        if "data_nascimento" in form.fields:
            form.fields["data_nascimento"].widget.input_type = "date"
        if "data" in form.fields and self.model is not ProgramacaoSala:
            form.fields["data"].widget.input_type = "date"
        if self.model is Escola and self.object and self.object.pk:
            form.fields["id_escola"].disabled = True
        return form

    def get_success_url(self):
        """Retorna à lista do mesmo catálogo depois de salvar."""
        if self.model is EquipeEvento and self.object:
            return reverse(self.catalog["list_url_name"], query={"atividade": self.object.atividade_id})
        return reverse(self.catalog["list_url_name"])

    def instance_funcao_id(self):
        return self.object.funcao_id if self.object and self.model is EquipeEvento else None

    def can_manage_room_schedules(self):
        """Indica se o formulário de sala também pode editar suas programações."""
        return self.model is Sala and self.request.user.has_perms(
            (
                "core.add_programacaosala",
                "core.change_programacaosala",
                "core.delete_programacaosala",
            )
        )

    def get_room_schedule_formset(self):
        """Monta o formset de programações associado à sala atual."""
        kwargs = {
            "instance": self.object if self.object is not None else Sala(),
            "prefix": "programacoes",
        }
        if self.request.method in ("POST", "PUT"):
            kwargs.update(data=self.request.POST, files=self.request.FILES)
        return SalaProgramacaoFormSet(**kwargs)

    def get_context_data(self, **kwargs):
        """Inclui as programações somente quando o usuário tem todas as permissões."""
        context = super().get_context_data(**kwargs)
        context["can_manage_room_schedules"] = self.can_manage_room_schedules()
        if context["can_manage_room_schedules"]:
            context["programacao_formset"] = kwargs.get(
                "programacao_formset"
            ) or self.get_room_schedule_formset()
        return context

    def form_valid(self, form):
        """Salva sala e programações na mesma transação quando aplicável."""
        if self.can_manage_room_schedules():
            formset = self.get_room_schedule_formset()
            if not formset.is_valid():
                return self.render_to_response(
                    self.get_context_data(form=form, programacao_formset=formset)
                )
            with transaction.atomic():
                self.object = form.save()
                formset.instance = self.object
                formset.save()
            messages.success(
                self.request,
                f"{self.catalog['singular'].capitalize()} e programações salvas com sucesso.",
            )
            return HttpResponseRedirect(self.get_success_url())
        messages.success(self.request, f"{self.catalog['singular'].capitalize()} salvo(a) com sucesso.")
        return super().form_valid(form)


class CatalogCreateView(CatalogFormMixin, CreateView):
    """Cria registros nos catálogos que permitem inclusão manual."""
    action = "add"

    def dispatch(self, request, *args, **kwargs):
        """Bloqueia inclusão nos catálogos definidos apenas para consulta."""
        if not self.catalog.get("allow_add", True):
            raise Http404("Inclusão indisponível para este cadastro.")
        return super().dispatch(request, *args, **kwargs)


class CatalogUpdateView(CatalogFormMixin, UpdateView):
    """Edita um registro do catálogo selecionado."""
    action = "change"


class CatalogDeleteView(CatalogMixin, DeleteView):
    """Exclui registros não protegidos por relacionamentos do domínio."""
    action = "delete"
    template_name = "management/confirm_delete.html"

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        if (self.model is TipoEvento and self.object.atividades.exists()) or (self.model is FuncaoEquipe and self.object.membros.exists()):
            messages.error(request, f"Não é possível excluir: {self.catalog['singular']} em uso.")
            return HttpResponseRedirect(self.get_success_url())
        return super().get(request, *args, **kwargs)

    def get_success_url(self):
        """Retorna à lista depois da exclusão."""
        if self.model is EquipeEvento and self.object:
            return reverse(self.catalog["list_url_name"], query={"atividade": self.object.atividade_id})
        return reverse(self.catalog["list_url_name"])

    def get_context_data(self, **kwargs):
        """Informa ao template o nome do registro e o destino de cancelamento."""
        context = super().get_context_data(**kwargs)
        context.update(object_label=self.catalog["singular"], cancel_url_name=self.catalog["list_url_name"])
        return context

    def form_valid(self, form):
        """Converte vínculos protegidos em uma mensagem compreensível ao usuário."""
        try:
            response = super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, f"Não foi possível excluir: este(a) {self.catalog['singular']} está em uso.")
            return HttpResponseRedirect(self.get_success_url())
        messages.success(self.request, f"{self.catalog['singular'].capitalize()} excluído(a) com sucesso.")
        return response
