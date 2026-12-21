from formularios.forms import formulario_para
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, ListView, UpdateView

from ..forms import AvaliacaoForm, CandidaturaAvaliadorForm, ChamadaAvaliadoresForm
from ..models import (
    AvaliadorEvento,
    Avaliacao,
    CandidaturaAvaliador,
    ChamadaAvaliadores,
    DesignacaoAvaliacao,
    Trabalho,
)
from .management_permission_mixin import ManagementPermissionMixin
from .searchable_list_mixin import SearchableListMixin


@login_required
def chamadas_avaliadores(request):
    """Apresenta chamadas publicadas e o estado da candidatura do usuário."""
    chamadas = (
        ChamadaAvaliadores.objects.filter(ativa=True)
        .filter(Q(inscricoes_fim__gte=timezone.now()) | Q(candidaturas__usuario=request.user))
        .select_related("atividade")
        .prefetch_related("candidaturas")
        .distinct()
    )
    candidaturas = {
        candidatura.chamada_id: candidatura
        for candidatura in request.user.candidaturas_avaliador.filter(chamada__in=chamadas)
    }
    for chamada in chamadas:
        chamada.candidatura_usuario = candidaturas.get(chamada.pk)
    return render(request, "avaliadores/chamadas.html", {"chamadas": chamadas})


@login_required
def candidatar_avaliador(request, pk):
    """Cria uma única candidatura enquanto a chamada estiver aberta."""
    chamada = get_object_or_404(ChamadaAvaliadores.objects.select_related("atividade"), pk=pk, ativa=True)
    existente = CandidaturaAvaliador.objects.filter(chamada=chamada, usuario=request.user).first()
    if existente:
        messages.info(request, "Você já enviou uma candidatura para esta chamada.")
        return redirect("chamadas_avaliadores")
    if not chamada.candidaturas_abertas:
        messages.error(request, "O período de candidaturas desta chamada está encerrado.")
        return redirect("chamadas_avaliadores")

    form = CandidaturaAvaliadorForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        candidatura = form.save(commit=False)
        candidatura.chamada = chamada
        candidatura.usuario = request.user
        try:
            candidatura.save()
        except IntegrityError:
            messages.info(request, "Você já enviou uma candidatura para esta chamada.")
        else:
            messages.success(request, "Candidatura enviada. A coordenação fará a análise.")
        return redirect("chamadas_avaliadores")
    return render(request, "avaliadores/candidatura_form.html", {"chamada": chamada, "form": form})


@login_required
def minhas_avaliacoes(request):
    """Lista apenas os trabalhos que foram explicitamente liberados ao avaliador."""
    designacoes = (
        DesignacaoAvaliacao.objects.filter(avaliador=request.user)
        .select_related("trabalho__inscricao__atividade", "avaliacao")
        .order_by("prazo", "trabalho__titulo")
    )
    agora = timezone.now()
    for designacao in designacoes:
        designacao.prazo_efetivo = prazo_avaliacao(designacao)
        designacao.atrasada = not designacao.concluida and bool(designacao.prazo_efetivo and designacao.prazo_efetivo < agora)
    return render(request, "avaliadores/minhas_avaliacoes.html", {"designacoes": designacoes, "convites": request.user.convites_avaliacao.select_related("atividade", "indicado_por")})


@login_required
@transaction.atomic
def preencher_avaliacao(request, pk):
    """Permite salvar rascunho e concluir o parecer de uma designação própria."""
    designacao = get_object_or_404(
        DesignacaoAvaliacao.objects.select_related("trabalho__inscricao__atividade", "avaliacao"),
        pk=pk,
        avaliador=request.user,
    )
    avaliacao, _ = Avaliacao.objects.get_or_create(designacao=designacao)
    convite = AvaliadorEvento.objects.filter(atividade=designacao.trabalho.inscricao.atividade, usuario=request.user).first()
    if convite and convite.status != AvaliadorEvento.Status.ACEITO:
        raise PermissionDenied
    prazo = prazo_avaliacao(designacao)
    finalizada = avaliacao.status == Avaliacao.Status.CONCLUIDA
    fora_do_prazo = bool(prazo and prazo < timezone.now())

    submissao_dinamica = formulario_para(designacao.trabalho, None, prefix="submissao-consulta")
    for campo in submissao_dinamica.fields.values():
        campo.disabled = True
    versao = designacao.trabalho.inscricao.atividade.formulario_avaliacao
    dinamico = formulario_para(avaliacao, versao, request.POST if request.method == "POST" else None,
                              request.FILES if request.method == "POST" else None,
                              prefix="din-avaliacao", finalizar=request.POST.get("acao") == "concluir")
    if request.method == "POST":
        if finalizada:
            messages.info(request, "Esta avaliação já foi concluída e está disponível somente para consulta.")
            return redirect("preencher_avaliacao", pk=designacao.pk)
        if fora_do_prazo:
            messages.error(request, "O prazo desta avaliação foi encerrado. Procure a coordenação do evento.")
            return redirect("minhas_avaliacoes")
        finalizar = request.POST.get("acao") == "concluir"
        form = AvaliacaoForm(request.POST, instance=avaliacao, finalizar=finalizar and not dinamico.versao)
        if all([form.is_valid(), dinamico.is_valid()]):
            avaliacao = form.save(commit=False)
            avaliacao.status = Avaliacao.Status.CONCLUIDA if finalizar else Avaliacao.Status.RASCUNHO
            avaliacao.concluida_em = timezone.now() if finalizar else None
            if dinamico.versao:
                avaliacao.resposta_formulario = dinamico.salvar(request.user)
            avaliacao.save()
            messages.success(request, "Avaliação concluída com sucesso." if finalizar else "Rascunho salvo.")
            if finalizar:
                return redirect("minhas_avaliacoes")
            return redirect("preencher_avaliacao", pk=designacao.pk)
    else:
        form = AvaliacaoForm(instance=avaliacao)
    if finalizada or fora_do_prazo:
        for field in list(form.fields.values()) + list(dinamico.fields.values()):
            field.disabled = True
    return render(
        request,
        "avaliadores/avaliacao_form.html",
        {"submissao_dinamica": submissao_dinamica, "dinamico": dinamico, "designacao": designacao, "avaliacao": avaliacao, "form": form, "prazo": prazo,
         "finalizada": finalizada, "fora_do_prazo": fora_do_prazo},
    )


class ChamadaAvaliadoresListView(ManagementPermissionMixin, SearchableListMixin, ListView):
    """Lista chamadas e totais de candidaturas para a coordenação."""
    model = ChamadaAvaliadores
    permission_required = "core.view_chamadaavaliadores"
    template_name = "management/chamada_list.html"
    context_object_name = "chamadas"
    search_fields = ("titulo", "atividade__titulo", "descricao", "requisitos")

    def get_queryset(self):
        """Carrega a atividade e contabiliza candidaturas totais e aprovadas."""
        return (
            super().get_queryset()
            .select_related("atividade")
            .annotate(
                total_candidaturas=Count("candidaturas", distinct=True),
                total_aprovadas=Count("candidaturas", filter=Q(candidaturas__status="aprovada"), distinct=True),
            )
            .order_by("inscricoes_inicio", "titulo")
        )


class ChamadaAvaliadoresFormMixin(ManagementPermissionMixin):
    """Compartilha a configuração de criação e edição de chamadas."""
    model = ChamadaAvaliadores
    form_class = ChamadaAvaliadoresForm
    template_name = "management/chamada_form.html"
    success_url = reverse_lazy("chamada_avaliadores_list")

    def get_initial(self):
        """Pré-seleciona a atividade recebida pela URL, quando válida."""
        initial = super().get_initial()
        if self.request.GET.get("atividade", "").isdigit():
            initial["atividade"] = self.request.GET["atividade"]
        return initial

    def form_valid(self, form):
        """Confirma ao usuário que a chamada foi persistida."""
        messages.success(self.request, "Chamada de avaliadores salva com sucesso.")
        return super().form_valid(form)


class ChamadaAvaliadoresCreateView(ChamadaAvaliadoresFormMixin, CreateView):
    """Cria uma chamada de avaliadores."""
    permission_required = "core.add_chamadaavaliadores"


class ChamadaAvaliadoresUpdateView(ChamadaAvaliadoresFormMixin, UpdateView):
    """Atualiza uma chamada de avaliadores existente."""
    permission_required = "core.change_chamadaavaliadores"


class CandidaturaManagementListView(ManagementPermissionMixin, SearchableListMixin, ListView):
    """Lista candidaturas de uma chamada para análise da coordenação."""
    model = CandidaturaAvaliador
    permission_required = "core.view_candidaturaavaliador"
    template_name = "management/candidatura_list.html"
    context_object_name = "candidaturas"
    search_fields = ("usuario__first_name", "usuario__last_name", "usuario__email", "area_atuacao", "temas_interesse")

    def dispatch(self, request, *args, **kwargs):
        """Carrega a chamada uma vez para reutilizá-la nos demais métodos."""
        self.chamada = get_object_or_404(ChamadaAvaliadores.objects.select_related("atividade"), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        """Restringe candidaturas à chamada e aplica o filtro de status."""
        queryset = super().get_queryset().filter(chamada=self.chamada).select_related("usuario", "analisada_por")
        status_filtro = self.request.GET.get("status")
        if status_filtro in CandidaturaAvaliador.Status.values:
            return queryset.filter(status=status_filtro)
        return queryset

    def get_context_data(self, **kwargs):
        """Expõe a chamada e o filtro atual para o template."""
        return super().get_context_data(**kwargs, chamada=self.chamada, status_filtro=self.request.GET.get("status", ""))


@permission_required("core.change_candidaturaavaliador", raise_exception=True)
@transaction.atomic
def decidir_candidatura(request, pk):
    """Aprova ou rejeita uma candidatura e registra quem tomou a decisão."""
    if request.method != "POST":
        raise PermissionDenied
    candidatura = get_object_or_404(CandidaturaAvaliador.objects.select_for_update(), pk=pk)
    novo_status = request.POST.get("acao")
    if novo_status not in {
        CandidaturaAvaliador.Status.APROVADA,
        CandidaturaAvaliador.Status.REJEITADA,
    }:
        raise PermissionDenied
    candidatura.status = novo_status
    candidatura.justificativa_decisao = request.POST.get("justificativa_decisao", "").strip()
    candidatura.analisada_por = request.user
    candidatura.analisada_em = timezone.now()
    candidatura.save(update_fields=("status", "justificativa_decisao", "analisada_por", "analisada_em", "atualizada_em"))
    messages.success(request, f"Candidatura marcada como {candidatura.get_status_display().lower()}.")
    return redirect("candidatura_avaliador_list", pk=candidatura.chamada_id)


@permission_required("core.view_designacaoavaliacao", raise_exception=True)
def gerenciar_designacoes(request, pk):
    """Inclui ou remove avaliadores dos trabalhos pertencentes à chamada."""
    chamada = get_object_or_404(ChamadaAvaliadores.objects.select_related("atividade"), pk=pk)
    atividade = chamada.atividade
    if request.method == "POST":
        acao = request.POST.get("acao", "designar")
        if acao == "remover":
            if not request.user.has_perm("core.delete_designacaoavaliacao"):
                raise PermissionDenied
            designacao = get_object_or_404(DesignacaoAvaliacao, pk=request.POST.get("designacao"), trabalho__inscricao__atividade=atividade)
            if designacao.concluida:
                messages.error(request, "Uma avaliação concluída não pode ter sua designação removida.")
            else:
                designacao.delete()
                messages.success(request, "Designação removida.")
            return redirect("designacao_avaliacao_manage", pk=chamada.pk)

        if not request.user.has_perm("core.add_designacaoavaliacao"):
            raise PermissionDenied

        trabalho = get_object_or_404(Trabalho, pk=request.POST.get("trabalho"), inscricao__atividade=atividade)
        candidatura = get_object_or_404(
            CandidaturaAvaliador,
            pk=request.POST.get("candidatura"),
            chamada=chamada,
            status=CandidaturaAvaliador.Status.APROVADA,
        )
        designacao = DesignacaoAvaliacao(
            trabalho=trabalho,
            avaliador=candidatura.usuario,
            prazo=chamada.avaliacoes_fim,
            liberada_por=request.user,
        )
        try:
            designacao.full_clean()
            designacao.save()
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        except IntegrityError:
            messages.info(request, "Este avaliador já está designado para o trabalho.")
        else:
            messages.success(request, "Trabalho liberado para o avaliador.")
        return redirect("designacao_avaliacao_manage", pk=chamada.pk)

    trabalhos = (
        Trabalho.objects.filter(inscricao__atividade=atividade)
        .select_related("inscricao__usuario")
        .prefetch_related("designacoes_avaliacao__avaliador", "designacoes_avaliacao__avaliacao", "coautores")
    )
    candidaturas = chamada.candidaturas.filter(status=CandidaturaAvaliador.Status.APROVADA).select_related("usuario")
    return render(
        request,
        "management/designacao_list.html",
        {"chamada": chamada, "trabalhos": trabalhos, "candidaturas": candidaturas},
    )


@login_required
def consultar_avaliacao_management(request, pk):
    """Exibe à coordenação o parecer e a identificação completa do trabalho."""
    if not (request.user.has_perm("core.view_avaliacao") or request.user.has_perm("core.change_atividade")):
        raise PermissionDenied
    avaliacao = get_object_or_404(
        Avaliacao.objects.select_related(
            "designacao__avaliador",
            "designacao__trabalho__inscricao__usuario",
            "designacao__trabalho__inscricao__atividade",
        ),
        pk=pk,
    )
    dinamico = formulario_para(avaliacao, None, prefix="consulta")
    for campo in dinamico.fields.values():
        campo.disabled = True
    return render(request, "management/avaliacao_detail.html", {"avaliacao": avaliacao, "dinamico": dinamico})


def prazo_avaliacao(designacao):
    atividade = designacao.trabalho.inscricao.atividade
    chamada = getattr(atividade, "chamada_avaliadores", None)
    return designacao.prazo or atividade.avaliacoes_fim or (chamada.avaliacoes_fim if chamada else None)


@login_required
def responder_convite_avaliacao(request, pk):
    if request.method != "POST":
        from django.http import HttpResponseNotAllowed
        return HttpResponseNotAllowed(["POST"])
    with transaction.atomic():
        convite = get_object_or_404(AvaliadorEvento.objects.select_for_update(), pk=pk, usuario=request.user)
        status = request.POST.get("status")
        if convite.status == AvaliadorEvento.Status.PENDENTE and status in (AvaliadorEvento.Status.ACEITO, AvaliadorEvento.Status.RECUSADO):
            convite.status = status
            convite.respondido_em = timezone.now()
            convite.save(update_fields=["status", "respondido_em"])
            messages.success(request, "Resposta ao convite registrada.")
    return redirect("minhas_avaliacoes")


@permission_required("core.change_atividade", raise_exception=True)
def avaliadores_evento(request, pk):
    from django import forms
    from django.contrib.auth import get_user_model
    from ..models import Atividade

    atividade = get_object_or_404(Atividade, pk=pk)

    class ConfiguracaoForm(forms.ModelForm):
        class Meta:
            model = Atividade
            fields = ["formulario_avaliacao", "avaliacoes_fim"]
            widgets = {"avaliacoes_fim": forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local", "class": "form-control"})}

    class AvaliadorChoiceField(forms.ModelChoiceField):
        def label_from_instance(self, usuario):
            educador = getattr(usuario, "educador", None)
            nome = (educador.nome_completo.strip() if educador else "") or usuario.get_full_name().strip()
            return nome or f"Usuário sem nome cadastrado (#{usuario.pk})"

    class ConviteForm(forms.Form):
        usuario = AvaliadorChoiceField(
            queryset=get_user_model().objects.filter(is_active=True).select_related("educador").order_by("educador__nome_completo", "first_name", "last_name", "pk"),
            label="Avaliador", widget=forms.Select(attrs={"class": "form-select"}),
        )

    config = ConfiguracaoForm(request.POST if request.method == "POST" and request.POST.get("acao") == "configurar" else None, instance=atividade)
    config.fields["formulario_avaliacao"].queryset = config.fields["formulario_avaliacao"].queryset.filter(publicada=True, formulario__tipo="avaliacao")
    convite_form = ConviteForm(request.POST if request.method == "POST" and request.POST.get("acao") == "convidar" else None)
    if request.method == "POST":
        acao = request.POST.get("acao")
        if acao == "configurar" and config.is_valid():
            config.save()
            messages.success(request, "Configuração da avaliação salva.")
            return redirect("avaliadores_evento", pk=pk)
        if acao == "convidar" and convite_form.is_valid():
            _, criado = AvaliadorEvento.objects.get_or_create(atividade=atividade, usuario=convite_form.cleaned_data["usuario"], defaults={"indicado_por": request.user})
            messages.info(request, "Convite disponível em Minhas avaliações." if criado else "Este usuário já foi indicado. Consulte o status abaixo.")
            return redirect("avaliadores_evento", pk=pk)
        if acao == "designar":
            if not atividade.formulario_avaliacao_id or not atividade.avaliacoes_fim:
                messages.error(request, "Selecione o formulário e o prazo das avaliações antes de distribuir trabalhos.")
            elif atividade.avaliacoes_fim <= timezone.now():
                messages.error(request, "Defina um prazo futuro para liberar trabalhos.")
            else:
                convite = get_object_or_404(AvaliadorEvento, pk=request.POST.get("avaliador"), atividade=atividade, status=AvaliadorEvento.Status.ACEITO)
                trabalho = get_object_or_404(Trabalho, pk=request.POST.get("trabalho"), inscricao__atividade=atividade)
                designacao = DesignacaoAvaliacao(trabalho=trabalho, avaliador=convite.usuario, liberada_por=request.user)
                try:
                    designacao.full_clean()
                    designacao.save()
                except ValidationError as exc:
                    messages.error(request, " ".join(exc.messages))
                except IntegrityError:
                    messages.error(request, "Avaliador já designado para este trabalho.")
                else:
                    messages.success(request, "Trabalho liberado para avaliação.")
            return redirect("avaliadores_evento", pk=pk)
        if acao == "remover":
            designacao = get_object_or_404(DesignacaoAvaliacao, pk=request.POST.get("designacao"), trabalho__inscricao__atividade=atividade)
            if hasattr(designacao, "avaliacao"):
                messages.error(request, "Uma avaliação iniciada deve ser preservada.")
            else:
                designacao.delete()
            return redirect("avaliadores_evento", pk=pk)
    convites = atividade.avaliadores_evento.select_related("usuario", "indicado_por")
    trabalhos = Trabalho.objects.filter(inscricao__atividade=atividade).prefetch_related("designacoes_avaliacao__avaliador", "designacoes_avaliacao__avaliacao")
    return render(request, "management/avaliadores_evento.html", {"atividade": atividade, "config": config, "convite_form": convite_form, "convites": convites, "aceitos": convites.filter(status="aceito"), "trabalhos": trabalhos})
