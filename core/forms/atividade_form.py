from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db.models import Case, Count, IntegerField, Value, When
from django.utils.html import format_html
from django.utils import timezone

from ..models import (
    Atividade,
    Cidade,
    Coautor,
    Educador,
    EvidenciaTrabalho,
    Inscricao,
    ProgramacaoSala,
    Refeicao,
    Trabalho,
    TrabalhoMunicipio,
)
from ..validators import somente_digitos, validate_cpf
from .bootstrap_form_mixin import BootstrapFormMixin


class ProgramacaoSalaCheckboxSelectMultiple(forms.CheckboxSelectMultiple):
    """Expõe os dados de cada programação para a filtragem no navegador."""

    programacoes_atuais = frozenset()
    modalidades_lotadas = frozenset()

    def create_option(self, name, value, *args, **kwargs):
        """Adiciona os metadados usados para agrupar e validar as opções."""
        option = super().create_option(name, value, *args, **kwargs)
        programacao = getattr(value, "instance", None)
        if programacao is not None:
            option["attrs"]["data-modalidade"] = programacao.modalidade
            option["attrs"]["data-tematica"] = str(programacao.tematica_id)
            option["attrs"]["data-data"] = programacao.dia.isoformat()
            option["attrs"]["data-data-label"] = programacao.dia.strftime("%d/%m/%Y")
            option["attrs"]["data-turno"] = programacao.turno
            option["attrs"]["data-turno-label"] = programacao.get_turno_display()
            option["attrs"]["data-descricao"] = programacao.descricao
            lotada = (
                programacao._ocupacao >= programacao.quantidade_max_participantes
                and programacao.pk not in self.programacoes_atuais
            )
            option["attrs"]["data-lotada"] = "true" if lotada else "false"
            if lotada or programacao.modalidade in self.modalidades_lotadas:
                option["attrs"]["disabled"] = True
                option["attrs"]["title"] = (
                    "A quantidade de vagas para esta modalidade foi atingida."
                    if programacao.modalidade in self.modalidades_lotadas
                    else "Esta sala está sem vagas."
                )
        return option


class ProgramacaoSalaMultipleChoiceField(forms.ModelMultipleChoiceField):
    """Apresenta cada programação como um cartão informativo selecionável."""

    def label_from_instance(self, programacao):
        """Monta o resumo visual exibido no cartão de uma programação."""
        return format_html(
            '<span class="program-card-content">'
            '<span class="program-card-heading">'
            '<strong>{}</strong>'
            '<span class="program-modality program-modality-{}">{}</span>'
            '</span>'
            '<span class="program-card-meta">'
            '<span><i class="bi bi-calendar3" aria-hidden="true"></i>{}</span>'
            '<span><i class="bi bi-clock" aria-hidden="true"></i>{}</span>'
            '<span><i class="bi bi-people" aria-hidden="true"></i>{}</span>'
            '</span>'
            '</span>',
            programacao.sala,
            programacao.modalidade,
            programacao.get_modalidade_display(),
            programacao.dia.strftime("%d/%m/%Y"),
            programacao.get_turno_display(),
            (
                "Sem vagas"
                if programacao._ocupacao >= programacao.quantidade_max_participantes
                else f"{programacao.quantidade_max_participantes - programacao._ocupacao} vaga(s) disponível(is)"
            ),
        )


class AtividadeForm(BootstrapFormMixin, forms.ModelForm):
    """Formulário administrativo para configurar uma atividade e seus prazos."""
    LIMITES_ARQUIVO_MB = {"imagem": 2, "logo": 1, "arquivo_programacao": 10}
    CAMPOS_ARQUIVO = tuple(LIMITES_ARQUIVO_MB)

    senha_padrao_evento = forms.CharField(
        label="Senha padrão do evento", required=False, strip=False, max_length=128,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        validators=[validate_password],
        help_text="Senha temporária para redefinir o acesso dos educadores. Use pelo menos 8 caracteres.",
    )

    def clean(self):
        cleaned_data = super().clean()
        for campo in self.CAMPOS_ARQUIVO:
            arquivo = self.files.get(self.add_prefix(campo))
            limite = self.LIMITES_ARQUIVO_MB[campo]
            if arquivo and arquivo.size > limite * 1024 * 1024:
                self.add_error(campo, f"O arquivo deve ter no máximo {limite} MB.")
        return cleaned_data

    def save(self, commit=True):
        senha = self.cleaned_data.get("senha_padrao_evento")
        if senha:
            self.instance.definir_senha_padrao(senha)
        return super().save(commit=commit)

    class Meta:
        model = Atividade
        fields = (
            "tipo", "modalidade", "vagas", "vagas_online", "titulo", "descricao", "endereco", "local", "link", "data_inicio", "data_fim",
            "inscricoes_inicio", "inscricoes_fim", "permite_submissao", "permite_refeicoes",
            "formulario_inscricao", "formulario_submissao", "formulario_avaliacao", "ativo", "imagem", "logo", "arquivo_programacao",
        )
        widgets = {
            "arquivo_programacao": forms.FileInput(),
            "descricao": forms.Textarea(attrs={"rows": 5}),
            "endereco": forms.TextInput(attrs={"placeholder": "Nome do local ou endereço completo"}),
            "local": forms.TextInput(attrs={"placeholder": "https://maps.app.goo.gl/..."}),
            "link": forms.URLInput(attrs={"placeholder": "https://..."}),
            "data_inicio": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "data_fim": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "inscricoes_inicio": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "inscricoes_fim": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "submissoes_fim": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        """Configura formatos HTML5 e textos de ajuda exibidos na administração."""
        super().__init__(*args, **kwargs)
        from formularios.models import VersaoFormulario
        for tipo in ("inscricao", "submissao", "avaliacao"):
            self.fields[f"formulario_{tipo}"].queryset = VersaoFormulario.objects.filter(publicada=True, formulario__tipo=tipo).select_related("formulario")
        self.fields["data_inicio"].label = "Inicio do evento"
        if self.instance.senha_padrao_evento:
            self.fields["senha_padrao_evento"].help_text = "Senha configurada. Deixe em branco para mantê-la."
        for campo in ("imagem", "logo"):
            self.fields[campo].widget.template_name = "core/widgets/imagem_atividade.html"
        for campo in self.CAMPOS_ARQUIVO:
            field = self.fields[campo]
            limite = f"Tamanho máximo para envio: {self.LIMITES_ARQUIVO_MB[campo]} MB por arquivo."
            field.help_text = f"{field.help_text} {limite}".strip()
        self.fields["data_fim"].label = "Termino do evento"
        self.fields["endereco"].help_text = "Informe o nome do local ou o endereço como texto."
        self.fields["local"].help_text = "Cole o link do local do evento no Google Maps."
        self.fields["link"].help_text = "Use este campo para informar o acesso ao evento on-line."
        for name in ("data_inicio", "data_fim", "inscricoes_inicio", "inscricoes_fim"):
            self.fields[name].input_formats = ["%Y-%m-%dT%H:%M"]
        self._apply_bootstrap_classes()


class RefeicaoForm(BootstrapFormMixin, forms.ModelForm):
    """Cadastra uma refeição oferecida durante uma atividade."""
    class Meta:
        model = Refeicao
        fields = ("tipo", "data", "horario")
        widgets = {
            "data": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "horario": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        """Configura os formatos aceitos pelos controles nativos de data e hora."""
        super().__init__(*args, **kwargs)
        self.fields["data"].input_formats = ["%Y-%m-%d"]
        self.fields["horario"].input_formats = ["%H:%M"]
        self._apply_bootstrap_classes()


class BaseAtividadeRefeicaoFormSet(forms.BaseInlineFormSet):
    """Valida em conjunto as refeições vinculadas a uma atividade."""

    def clean(self):
        """Exige que cada refeição esteja dentro do período da atividade."""
        super().clean()
        if any(self.errors) or not self.instance.data_inicio or not self.instance.data_fim:
            return
        inicio = timezone.localtime(self.instance.data_inicio).date()
        fim = timezone.localtime(self.instance.data_fim).date()
        for form in self.forms:
            if not hasattr(form, "cleaned_data") or form.cleaned_data.get("DELETE"):
                continue
            data = form.cleaned_data.get("data")
            if data and not inicio <= data <= fim:
                form.add_error(
                    "data", "A data da refeição deve estar dentro do período da atividade."
                )


AtividadeRefeicaoFormSet = forms.inlineformset_factory(
    Atividade,
    Refeicao,
    form=RefeicaoForm,
    formset=BaseAtividadeRefeicaoFormSet,
    fields=("tipo", "data", "horario"),
    extra=0,
    can_delete=True,
)


class TrabalhoForm(BootstrapFormMixin, forms.ModelForm):
    """Combina o PDF e a autoria com os metadados do modelo da atividade."""

    LIMITES = {
        "resumo": 1100,
        "apresentacao": 1100,
        "caracterizacao_publico": 500,
        "objetivo_geral": 300,
        "objetivos_especificos": 500,
        "desenvolvimento_metodologico": 6000,
        "consideracoes": 2000,
        "referencias": 1000,
    }
    TURNOS = (("manha", "Manhã"), ("tarde", "Tarde"), ("noite", "Noite"))
    CAMPOS_COMUNS_OBRIGATORIOS = (
        "titulo",
        "arquivo",
        "aceitou_termo_relato",
        "aceitou_originalidade",
        "periodo_inicio",
        "periodo_fim",
        "turnos",
        "duracao",
        "carga_horaria",
        "caracterizacao_publico",
        "objetivo_geral",
        "objetivos_especificos",
        "desenvolvimento_metodologico",
        "consideracoes",
        "referencias",
    )
    CAMPOS_TRABALHO_ACADEMICO = ("modalidade_apresentacao", "resumo")
    CAMPOS_RELATO_EXPERIENCIA = (
        "apresentacao",
        "estado",
        "autorizacao_imagens",
    )

    turnos = forms.MultipleChoiceField(
        label="Turnos de desenvolvimento da atividade",
        choices=TURNOS,
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )

    class Meta:
        model = Trabalho
        fields = (
            "titulo",
            "modalidade_apresentacao",
            "eixo_proposta",
            "resumo",
            "apresentacao",
            "periodo_inicio",
            "periodo_fim",
            "turnos",
            "duracao",
            "carga_horaria",
            "estado",
            "caracterizacao_publico",
            "objetivo_geral",
            "objetivos_especificos",
            "desenvolvimento_metodologico",
            "consideracoes",
            "referencias",
            "arquivo",
            "autorizacao_imagens",
            "aceitou_termo_imagem",
            "aceitou_termo_relato",
            "aceitou_termo_cessao",
            "aceitou_originalidade",
        )
        widgets = {
            "titulo": forms.TextInput(attrs={"placeholder": "Informe o título da proposta/prática"}),
            "resumo": forms.Textarea(
                attrs={
                    "rows": 7,
                    "placeholder": "justificativa dos conteúdo(s) abordado(s)",
                }
            ),
            "apresentacao": forms.Textarea(attrs={"rows": 7}),
            "periodo_inicio": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "periodo_fim": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "duracao": forms.TextInput(attrs={"placeholder": "Ex.: 2 dias, 3 semanas ou 1 semestre"}),
            "caracterizacao_publico": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "descreva nº de participantes/estudantes beneficiados; ciclo e ano",
                }
            ),
            "objetivo_geral": forms.Textarea(
                attrs={"rows": 3, "placeholder": "insira apenas um objetivo"}
            ),
            "objetivos_especificos": forms.Textarea(attrs={"rows": 4}),
            "desenvolvimento_metodologico": forms.Textarea(
                attrs={"rows": 8, "placeholder": "relato detalhado do ocorrido"}
            ),
            "consideracoes": forms.Textarea(
                attrs={
                    "rows": 7,
                    "placeholder": (
                        "justifique porque a ação é uma experiência exitosa, ressaltando "
                        "o que estudantes aprenderam e o que o(a) educador(a) aprendeu com "
                        "o desenvolvimento da atividade"
                    ),
                }
            ),
            "referencias": forms.Textarea(attrs={"rows": 5}),
            "autorizacao_imagens": forms.RadioSelect,
            "arquivo": forms.ClearableFileInput(attrs={"accept": "application/pdf,.pdf"}),
        }

    def __init__(self, *args, required=True, modelo_submissao=Atividade.ModeloSubmissao.ACADEMICO, **kwargs):
        """Permite exibir o formulário sem exigir trabalho na inscrição simples."""
        super().__init__(*args, **kwargs)
        self.modelo_submissao = modelo_submissao
        for field in self.fields.values():
            field.required = False
        campos_obrigatorios = list(self.CAMPOS_COMUNS_OBRIGATORIOS)
        if modelo_submissao == Atividade.ModeloSubmissao.RELATO_EXPERIENCIA:
            campos_obrigatorios.extend(self.CAMPOS_RELATO_EXPERIENCIA)
        else:
            campos_obrigatorios.extend(self.CAMPOS_TRABALHO_ACADEMICO)
        for nome_campo in campos_obrigatorios:
            self.fields[nome_campo].required = required
        modalidade_apresentacao = (
            self.data.get(self.add_prefix("modalidade_apresentacao"))
            if self.is_bound
            else self.instance.modalidade_apresentacao
        )
        self.fields["eixo_proposta"].required = bool(
            required
            and modelo_submissao == Atividade.ModeloSubmissao.ACADEMICO
            and modalidade_apresentacao == Trabalho.ModalidadeApresentacao.ONLINE
        )
        self.fields["arquivo"].required = required and not bool(self.instance.pk)
        for nome_campo, limite in self.LIMITES.items():
            self.fields[nome_campo].widget.attrs["maxlength"] = limite
            self.fields[nome_campo].widget.attrs["data-character-limit"] = limite
        self.fields["titulo"].widget.attrs["data-character-limit"] = 200
        self.fields["periodo_inicio"].input_formats = ["%Y-%m-%d"]
        self.fields["periodo_fim"].input_formats = ["%Y-%m-%d"]
        self._apply_bootstrap_classes()

    def clean(self):
        """Valida limites e mantém apenas os campos do modelo de submissão escolhido."""
        cleaned_data = super().clean()
        for nome_campo, limite in self.LIMITES.items():
            valor = (cleaned_data.get(nome_campo) or "").strip()
            if len(valor) > limite:
                self.add_error(
                    nome_campo,
                    f"Este campo deve ter no máximo {limite} caracteres.",
                )
        inicio = cleaned_data.get("periodo_inicio")
        fim = cleaned_data.get("periodo_fim")
        if inicio and fim and fim < inicio:
            self.add_error("periodo_fim", "A data final deve ser igual ou posterior à inicial.")
        if self.modelo_submissao == Atividade.ModeloSubmissao.ACADEMICO:
            for nome_campo in self.CAMPOS_RELATO_EXPERIENCIA:
                cleaned_data[nome_campo] = None if nome_campo in {
                    "periodo_inicio", "periodo_fim", "carga_horaria", "estado"
                } else (False if nome_campo == "aceitou_termo_imagem" else "")
            cleaned_data["turnos"] = []
            if cleaned_data.get("modalidade_apresentacao") != Trabalho.ModalidadeApresentacao.ONLINE:
                cleaned_data["eixo_proposta"] = None
        else:
            for nome_campo in self.CAMPOS_TRABALHO_ACADEMICO:
                cleaned_data[nome_campo] = ""
            cleaned_data["eixo_proposta"] = None
        aceitou_termos = bool(cleaned_data.get("aceitou_termo_relato"))
        cleaned_data["aceitou_termo_cessao"] = aceitou_termos
        cleaned_data["aceitou_termo_imagem"] = (
            aceitou_termos
            if self.modelo_submissao == Atividade.ModeloSubmissao.RELATO_EXPERIENCIA
            else False
        )
        return cleaned_data

    def clean_arquivo(self):
        """Confere MIME e assinatura do arquivo, além dos validadores do model."""
        arquivo = self.cleaned_data.get("arquivo")
        if arquivo and hasattr(arquivo, "content_type"):
            header = arquivo.read(5)
            arquivo.seek(0)
            if arquivo.content_type != "application/pdf" or header != b"%PDF-":
                raise forms.ValidationError("Envie um arquivo PDF válido.")
        return arquivo


class TrabalhoMunicipioForm(BootstrapFormMixin, forms.ModelForm):
    """Registra um município alcançado e sua quantidade de participantes."""
    class Meta:
        model = TrabalhoMunicipio
        fields = ("cidade", "participantes")
        widgets = {"participantes": forms.NumberInput(attrs={"min": 1})}

    def __init__(self, *args, estado=None, **kwargs):
        """Limita as cidades ao estado selecionado no relato de experiência."""
        super().__init__(*args, **kwargs)
        self.fields["cidade"].queryset = Cidade.objects.none()
        if estado:
            self.fields["cidade"].queryset = Cidade.objects.filter(estado=estado)
        elif self.instance.pk:
            self.fields["cidade"].queryset = Cidade.objects.filter(
                estado=self.instance.cidade.estado
            )
        self._apply_bootstrap_classes()


class BaseTrabalhoMunicipioFormSet(forms.BaseInlineFormSet):
    """Valida a relação de municípios alcançados pelo trabalho."""

    def clean(self):
        """Exige ao menos um município e impede cidades duplicadas."""
        super().clean()
        if any(self.errors):
            return
        cidades_informadas = set()
        total_formularios_ativos = 0
        for form in self.forms:
            if not hasattr(form, "cleaned_data") or form.cleaned_data.get("DELETE"):
                continue
            cidade = form.cleaned_data.get("cidade")
            participantes = form.cleaned_data.get("participantes")
            if not cidade and not participantes:
                continue
            total_formularios_ativos += 1
            if cidade and cidade.pk in cidades_informadas:
                raise forms.ValidationError("O mesmo município foi informado mais de uma vez.")
            if cidade:
                cidades_informadas.add(cidade.pk)
        if not total_formularios_ativos:
            raise forms.ValidationError("Informe pelo menos um município alcançado.")


TrabalhoMunicipioFormSet = forms.inlineformset_factory(
    Trabalho,
    TrabalhoMunicipio,
    form=TrabalhoMunicipioForm,
    formset=BaseTrabalhoMunicipioFormSet,
    fields=("cidade", "participantes"),
    extra=1,
    can_delete=True,
)


class EvidenciaTrabalhoForm(BootstrapFormMixin, forms.ModelForm):
    """Recebe uma imagem que comprova a efetivação da ação."""
    class Meta:
        model = EvidenciaTrabalho
        fields = ("arquivo",)
        widgets = {
            "arquivo": forms.ClearableFileInput(
                attrs={"accept": "image/jpeg,image/png,.jpg,.jpeg,.png"}
            )
        }

    def __init__(self, *args, **kwargs):
        """Mantém evidências opcionais enquanto o usuário preenche o formulário."""
        super().__init__(*args, **kwargs)
        self.fields["arquivo"].required = False
        self._apply_bootstrap_classes()

    def clean_arquivo(self):
        """Confere a assinatura binária para aceitar somente imagens JPG ou PNG."""
        arquivo = self.cleaned_data.get("arquivo")
        if not arquivo or not hasattr(arquivo, "read"):
            return arquivo
        assinatura = arquivo.read(8)
        arquivo.seek(0)
        eh_jpeg = assinatura.startswith(b"\xff\xd8\xff")
        eh_png = assinatura == b"\x89PNG\r\n\x1a\n"
        if not (eh_jpeg or eh_png):
            raise forms.ValidationError("Envie uma imagem JPG ou PNG válida.")
        return arquivo


class BaseEvidenciaTrabalhoFormSet(forms.BaseInlineFormSet):
    """Exige de uma a duas evidências válidas em cada submissão de trabalho."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        evidencias_ativas = 0
        for form in self.forms:
            if not hasattr(form, "cleaned_data") or form.cleaned_data.get("DELETE"):
                continue
            if form.cleaned_data.get("arquivo") or form.instance.pk:
                evidencias_ativas += 1
        if not evidencias_ativas:
            raise forms.ValidationError(
                "Envie pelo menos uma foto de evidência em formato JPG ou PNG."
            )


EvidenciaTrabalhoFormSet = forms.inlineformset_factory(
    Trabalho,
    EvidenciaTrabalho,
    form=EvidenciaTrabalhoForm,
    formset=BaseEvidenciaTrabalhoFormSet,
    fields=("arquivo",),
    extra=2,
    max_num=2,
    validate_max=True,
    can_delete=True,
)


class CoautorForm(BootstrapFormMixin, forms.ModelForm):
    """Seleciona um usuário ativo e registra seu papel e ordem de autoria."""
    class Meta:
        model = Coautor
        fields = ("usuario", "papel", "ordem", "nome", "email")
        widgets = {
            "usuario": forms.HiddenInput(),
            "ordem": forms.NumberInput(attrs={"min": 1}),
            "nome": forms.TextInput(attrs={"readonly": True, "tabindex": "-1"}),
            "email": forms.EmailInput(attrs={"readonly": True, "tabindex": "-1"}),
        }

    def __init__(self, *args, **kwargs):
        """Restringe a seleção a usuários ativos cadastrados na plataforma."""
        super().__init__(*args, **kwargs)
        self.fields["usuario"].queryset = get_user_model().objects.filter(is_active=True)
        self.fields["usuario"].required = True
        self.fields["papel"].required = True
        self.fields["ordem"].required = True
        self.fields["nome"].required = False
        self.fields["email"].required = False
        self._apply_bootstrap_classes()

    def clean(self):
        """Obtém nome e e-mail do cadastro, sem confiar nos campos enviados pelo navegador."""
        cleaned_data = super().clean()
        usuario = cleaned_data.get("usuario")
        if usuario:
            cleaned_data["nome"] = usuario.get_full_name() or usuario.get_username()
            cleaned_data["email"] = usuario.email
        return cleaned_data


class BaseCoautorFormSet(forms.BaseInlineFormSet):
    """Valida participantes, papéis e ordem da autoria antes de persistir."""

    def clean(self):
        """Rejeita o mesmo usuário informado mais de uma vez."""
        super().clean()
        usuarios = set()
        ordens = set()
        autores = 0
        for form in self.forms:
            if not hasattr(form, "cleaned_data") or form.cleaned_data.get("DELETE"):
                continue
            usuario = form.cleaned_data.get("usuario")
            if not usuario:
                continue
            if usuario.pk in usuarios:
                raise forms.ValidationError("A mesma pessoa foi informada mais de uma vez.")
            usuarios.add(usuario.pk)
            ordem = form.cleaned_data.get("ordem")
            if ordem in ordens:
                raise forms.ValidationError("A ordem de autoria não pode ser repetida.")
            ordens.add(ordem)
            if form.cleaned_data.get("papel") == Coautor.Papel.AUTOR:
                autores += 1
                if ordem != 1:
                    raise forms.ValidationError("O autor deve ocupar a primeira posição.")
        if autores != 1:
            raise forms.ValidationError("Informe exatamente um autor para o trabalho.")
        if ordens != set(range(1, len(usuarios) + 1)):
            raise forms.ValidationError("A ordem de autoria deve ser sequencial, começando em 1.")


CoautorFormSet = forms.inlineformset_factory(
    Trabalho,
    Coautor,
    form=CoautorForm,
    formset=BaseCoautorFormSet,
    fields=("usuario", "papel", "ordem", "nome", "email"),
    extra=1,
    can_delete=True,
)


class ParticipacaoInscricaoForm(BootstrapFormMixin, forms.Form):
    """Valida as escolhas de participação em uma atividade."""
    modalidade_inscricao = forms.ChoiceField(
        label="Modalidade de participação",
        required=True,
        error_messages={"required": "Selecione a modalidade de participação."},
    )
    refeicoes = forms.ModelMultipleChoiceField(
        label="Refeições disponíveis",
        queryset=Refeicao.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Marque uma ou mais refeições. Disponível somente para participação presencial.",
    )
    programacoes = ProgramacaoSalaMultipleChoiceField(
        label="Programações disponíveis",
        queryset=ProgramacaoSala.objects.none(),
        required=False,
        error_messages={"required": "Selecione pelo menos uma sala disponível."},
        widget=ProgramacaoSalaCheckboxSelectMultiple,
        help_text="Selecione pelo menos uma sala da modalidade escolhida.",
    )

    def __init__(self, *args, **kwargs):
        """Adapta modalidades, refeições e programações à atividade selecionada."""
        atividade = kwargs.pop("atividade")
        inscricao = kwargs.pop("inscricao", None)
        super().__init__(*args, **kwargs)
        self._atividade = atividade
        self._inscricao_id = inscricao.pk if inscricao else None
        import json
        vagas_modalidades = {
            m: atividade.vagas_por_modalidade(m, self._inscricao_id)
            for m, _ in atividade.modalidades_disponiveis
        }
        self.fields["modalidade_inscricao"].widget.attrs["data-vagas-modalidades"] = json.dumps(vagas_modalidades)
        self.modalidades_lotadas = [
            m for m, _ in atividade.modalidades_disponiveis
            if atividade.vagas_por_modalidade(m, self._inscricao_id) <= 0
        ]
        self.fields["modalidade_inscricao"].widget.attrs["data-modalidades-lotadas"] = ",".join(self.modalidades_lotadas)
        self._programacoes_atuais = (
            set(inscricao.programacoes.values_list("pk", flat=True)) if inscricao else set()
        )
        self.fields["programacoes"].widget.programacoes_atuais = self._programacoes_atuais
        self.fields["programacoes"].widget.modalidades_lotadas = self.modalidades_lotadas
        modalidades_atividade = tuple(atividade.modalidades_disponiveis)
        self._modalidades_atividade = {valor for valor, _rotulo in modalidades_atividade}
        self.fields["modalidade_inscricao"].choices = (
            ("", "Selecione a modalidade de participação"),
            *modalidades_atividade,
        )
        modalidades_disponiveis = [
            valor for valor, _rotulo in modalidades_atividade
        ]
        ordem_turnos = Case(
            When(turno=ProgramacaoSala.Turno.MANHA, then=Value(1)),
            When(turno=ProgramacaoSala.Turno.TARDE, then=Value(2)),
            When(turno=ProgramacaoSala.Turno.NOITE, then=Value(3)),
            default=Value(4),
            output_field=IntegerField(),
        )
        programacoes = atividade.programacoes.select_related(
            "sala", "tematica"
        ).filter(modalidade__in=modalidades_disponiveis, publica=False).annotate(
            _ordem_turno=ordem_turnos,
            _ocupacao=Count("inscricoes", distinct=True),
        ).order_by("data", "_ordem_turno", "sala__nome", "modalidade")
        self.fields["programacoes"].queryset = programacoes
        tem_programacoes = programacoes.exists()
        self.fields["programacoes"].required = tem_programacoes
        self.programacoes_tematicas = list(
            programacoes.order_by("tematica__nome")
            .values_list("tematica_id", "tematica__nome")
            .distinct()
        )
        self.programacoes_datas = list(programacoes.dates("data", "day"))
        if atividade.permite_refeicoes and atividade.aceita_modalidade(Inscricao.Modalidade.PRESENCIAL):
            self.fields["refeicoes"].queryset = atividade.refeicoes.order_by(
                "data", "horario", "tipo"
            )
        if Inscricao.Modalidade.PRESENCIAL in self.modalidades_lotadas:
            self.fields["refeicoes"].widget.attrs["disabled"] = True
        if inscricao:
            self.fields["modalidade_inscricao"].initial = inscricao.modalidade
            self.fields["programacoes"].initial = inscricao.programacoes.filter(publica=False)
            self.fields["refeicoes"].initial = inscricao.refeicoes.all()
        else:
            self.fields["modalidade_inscricao"].initial = ""
        self._apply_bootstrap_classes()

    def clean_modalidade_inscricao(self):
        """Valida novamente a escolha contra as modalidades da atividade."""
        modalidade = self.cleaned_data["modalidade_inscricao"]
        if not modalidade:
            return modalidade
        if modalidade not in self._modalidades_atividade:
            raise forms.ValidationError("Esta modalidade não está disponível para a atividade.")
        if self._atividade.vagas_por_modalidade(modalidade, self._inscricao_id) <= 0:
            raise forms.ValidationError("A quantidade de vagas para esta modalidade foi atingida.")
        return modalidade

    def clean(self):
        """Valida vagas, programações e refeições contra a modalidade geral."""
        cleaned_data = super().clean()
        programacoes = cleaned_data.get("programacoes")
        refeicoes = cleaned_data.get("refeicoes")
        modalidade = cleaned_data.get("modalidade_inscricao")
        if programacoes:
            # Reconta ao validar: o formulário pode ter sido aberto antes da última vaga.
            for programacao in programacoes:
                if programacao.pk in self._programacoes_atuais:
                    continue
                ocupacao = programacao.inscricoes.exclude(pk=self._inscricao_id).count()
                if ocupacao >= programacao.quantidade_max_participantes:
                    self.add_error(
                        "programacoes",
                        f"A sala {programacao.sala} ({programacao.get_turno_display()} "
                        f"de {programacao.dia:%d/%m/%Y}) está sem vagas. Escolha outra sala.",
                    )
            # Limite por data e turno desativado para permitir várias salas.
            # horarios = set()
            # for programacao in programacoes:
            #     horario = (programacao.dia, programacao.turno)
            #     if horario in horarios:
            #         self.add_error(
            #             "programacoes",
            #             "Escolha apenas uma programação por turno em cada data.",
            #         )
            #         break
            #     horarios.add(horario)
            if any(
                programacao.modalidade not in self._modalidades_atividade
                for programacao in programacoes
            ):
                self.add_error(
                    "programacoes",
                    "Uma das programações selecionadas não está disponível para esta atividade.",
                )
            if modalidade and any(
                programacao.modalidade != modalidade for programacao in programacoes
            ):
                self.add_error(
                    "programacoes",
                    "Selecione somente salas da modalidade de participação escolhida.",
                )
        if refeicoes and modalidade != Inscricao.Modalidade.PRESENCIAL:
            self.add_error(
                "refeicoes",
                "A seleção de refeições está disponível somente para a modalidade presencial.",
            )
        return cleaned_data


class DadosPessoaisInscricaoForm(ParticipacaoInscricaoForm, forms.ModelForm):
    """Coleta os dados do educador e as escolhas da inscrição."""
    cpf = forms.CharField(
        label="CPF",
        max_length=14,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "placeholder": "000.000.000-00"}),
    )
    representante_estado_undime_consed = forms.TypedChoiceField(
        label="Você é representante do Estado pela Undime ou pelo Consed?",
        choices=(
            ("sim", "Sim"),
            ("nao", "Não"),
        ),
        coerce=lambda valor: valor == "sim",
        empty_value=None,
        required=True,
        widget=forms.RadioSelect(attrs={"class": "registration-representative-options"}),
        error_messages={"required": "Informe se você representa o Estado pela Undime ou pelo Consed."},
    )

    class Meta:
        model = Educador
        fields = (
            "modalidade_inscricao",
            "programacoes",
            "refeicoes",
            "nome_social",
            "cpf",
            "data_nascimento",
            "genero",
            "cor_raca",
            "telefone",
            "estado_civil",
            "representante_estado_undime_consed",
        )
        widgets = {
            "data_nascimento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "telefone": forms.TextInput(attrs={"type": "tel", "placeholder": "(00) 00000-0000"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        resposta_representante = self.instance.representante_estado_undime_consed
        if not self.is_bound and resposta_representante is not None:
            self.initial["representante_estado_undime_consed"] = (
                "sim" if resposta_representante else "nao"
            )
        for name in (
            "cpf",
            "data_nascimento",
            "genero",
            "cor_raca",
            "telefone",
            "estado_civil",
        ):
            self.fields[name].required = True
        self.fields["data_nascimento"].input_formats = ["%Y-%m-%d"]

    def clean_cpf(self):
        """Valida e salva o CPF sem máscara para manter o banco consistente."""
        digits = somente_digitos(self.cleaned_data["cpf"])
        validate_cpf(digits)
        return digits


class TrabalhoTermosForm(BootstrapFormMixin, forms.ModelForm):
    """Valida somente os termos fixos; o conteúdo pertence ao formulário dinâmico."""
    class Meta:
        model = Trabalho
        fields = ("aceitou_termo_relato", "aceitou_originalidade")

    def __init__(self, *args, required=True, modelo_submissao=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.modelo_submissao = modelo_submissao
        for field in self.fields.values():
            field.required = required
        self._apply_bootstrap_classes()
