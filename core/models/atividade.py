import re
from urllib.parse import quote_plus

from django.core.exceptions import ValidationError
from django.core.signing import Signer
from django.db import models
from django.utils import timezone


class Atividade(models.Model):
    avaliacoes_fim = models.DateTimeField("prazo das avaliações", null=True, blank=True)
    formulario_inscricao = models.ForeignKey("formularios.VersaoFormulario", on_delete=models.PROTECT, null=True, blank=True, related_name="atividades_inscricao", verbose_name="formulário de inscrição")
    formulario_submissao = models.ForeignKey("formularios.VersaoFormulario", on_delete=models.PROTECT, null=True, blank=True, related_name="atividades_submissao", verbose_name="formulário de submissão")
    formulario_avaliacao = models.ForeignKey("formularios.VersaoFormulario", on_delete=models.PROTECT, null=True, blank=True, related_name="atividades_avaliacao", verbose_name="formulário de avaliação")
    """Evento, palestra ou curso que aceita inscrições de educadores."""
    SALT_PROGRAMACAO_PUBLICA = "core.atividade.programacao-publica"

    class Tipo(models.TextChoices):
        EVENTO = "evento", "Evento"
        PALESTRA = "palestra", "Palestra"
        CURSO = "curso", "Curso"

    class ModalidadeParticipacao(models.TextChoices):
        ONLINE = "online", "On-line"
        PRESENCIAL = "presencial", "Presencial"
        AMBAS = "ambas", "On-line e presencial"

    class ModeloSubmissao(models.TextChoices):
        ACADEMICO = "academico", "Trabalho acadêmico"
        RELATO_EXPERIENCIA = "relato", "Relato de experiência"

    tipo = models.ForeignKey(
        "TipoEvento", verbose_name="tipo de evento", to_field="codigo",
        db_column="tipo", on_delete=models.PROTECT, default="evento",
        related_name="atividades",
    )
    modalidade = models.CharField(
        "modalidade",
        max_length=10,
        choices=ModalidadeParticipacao.choices,
        default=ModalidadeParticipacao.PRESENCIAL,
    )
    vagas = models.PositiveIntegerField("vagas presenciais", default=0, help_text="Limite de inscrições presenciais no evento. Zero significa sem vagas.")
    vagas_online = models.PositiveIntegerField("vagas on-line", default=0, help_text="Limite de inscrições on-line no evento. Zero significa sem vagas.")
    titulo = models.CharField("título", max_length=180)
    senha_padrao_evento = models.CharField(max_length=128, blank=True, editable=False)

    senha_padrao_evento_criptografada = models.TextField(blank=True, editable=False)

    def definir_senha_padrao(self, senha):
        from django.contrib.auth.hashers import make_password
        from core.services.senha_evento import criptografar_senha

        self.senha_padrao_evento = make_password(senha)
        self.senha_padrao_evento_criptografada = criptografar_senha(senha)

    @property
    def senha_padrao_evento_visivel(self):
        from django.contrib.auth.hashers import check_password
        from core.services.senha_evento import descriptografar_senha

        senha = descriptografar_senha(self.senha_padrao_evento_criptografada)
        if senha and check_password(senha, self.senha_padrao_evento):
            return senha
        return ""

    @classmethod
    def eventos_para_redefinicao(cls):
        return cls.objects.filter(tipo=cls.Tipo.EVENTO)

    logo = models.ImageField(
        "logo do evento", upload_to="atividades/logos/", blank=True,
        help_text="Exibido ao lado do tipo de atividade nas inscrições abertas. Prefira uma imagem quadrada.",
    )
    imagem = models.ImageField(
        "imagem do evento", upload_to="atividades/imagens/", blank=True,
        help_text="Exibida no card do painel. Recomenda-se uma imagem horizontal em 16:9.",
    )
    descricao = models.TextField("descrição")
    endereco = models.CharField("endereço", max_length=255, blank=True)
    local = models.CharField("link Local do evento", max_length=255, blank=True)
    link = models.URLField("link do evento on-line", max_length=500, blank=True)
    data_inicio = models.DateTimeField("início")
    data_fim = models.DateTimeField("término")
    inscricoes_inicio = models.DateTimeField("início das inscrições", null=True, blank=True)
    inscricoes_fim = models.DateTimeField("fim das inscrições")
    arquivo_programacao = models.FileField(
        "arquivo da programação",
        upload_to="atividades/programacoes/",
        blank=True,
    )
    programacoes = models.ManyToManyField(
        "ProgramacaoSala",
        verbose_name="programações disponíveis",
        related_name="atividades",
        blank=True,
    )
    permite_refeicoes = models.BooleanField("permite selecionar refeições na inscrição", default=False)
    permite_submissao = models.BooleanField("permite submissão de trabalho", default=False)
    modelo_submissao = models.CharField(
        "modelo para cadastro do trabalho",
        max_length=12,
        choices=ModeloSubmissao.choices,
        default=ModeloSubmissao.ACADEMICO,
        help_text=(
            "O trabalho acadêmico solicita modalidade, eixo da proposta e apresentação. O relato de "
            "experiência solicita a caracterização e a proposta detalhada."
        ),
    )
    submissoes_fim = models.DateTimeField("fim das submissões", null=True, blank=True)
    ativo = models.BooleanField("ativo", default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_atividade"
        verbose_name = "atividade"
        verbose_name_plural = "atividades"
        ordering = ("data_inicio", "titulo")
        permissions = (("view_relatorios", "Pode consultar relatórios"),)

    def save(self, *args, **kwargs):
        from core.services.imagens_atividade import CONFIGURACOES_IMAGENS, otimizar_imagem_atividade

        update_fields = kwargs.get("update_fields")
        for campo in CONFIGURACOES_IMAGENS:
            if update_fields is not None and campo not in update_fields:
                continue
            arquivo = getattr(self, campo)
            if arquivo and not arquivo._committed:
                setattr(self, campo, otimizar_imagem_atividade(arquivo, campo))
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.titulo

    def get_tipo_display(self):
        return str(self.tipo)

    @property
    def token_programacao_publica(self):
        return Signer(salt=self.SALT_PROGRAMACAO_PUBLICA).sign(self.pk)

    def clean(self):
        """Valida a coerência entre local, datas de inscrição e submissão."""
        errors = {}
        for tipo in ("inscricao", "submissao", "avaliacao"):
            versao = getattr(self, f"formulario_{tipo}", None)
            if versao and (not versao.publicada or versao.formulario.tipo != tipo):
                errors[f"formulario_{tipo}"] = "Selecione uma versão publicada do tipo correto."

        if self.modalidade in (
            self.ModalidadeParticipacao.PRESENCIAL,
            self.ModalidadeParticipacao.AMBAS,
        ) and not (self.endereco or self.local):
            errors["local"] = "Informe o endereço da atividade presencial."
        if self.data_inicio and self.data_fim and self.data_fim < self.data_inicio:
            errors["data_fim"] = "O término deve ocorrer depois do início."
        if self.inscricoes_inicio and self.inscricoes_fim and self.inscricoes_fim < self.inscricoes_inicio:
            errors["inscricoes_fim"] = "O fim das inscrições deve ocorrer depois do início."
        # Permite manter as inscrições abertas durante a atividade.
        # if self.inscricoes_fim and self.data_inicio and self.inscricoes_fim > self.data_inicio:
        #     errors["inscricoes_fim"] = "As inscrições devem terminar até o início da atividade."
        if errors:
            raise ValidationError(errors)

    @property
    def modalidades_disponiveis(self):
        """Retorna as modalidades que podem ser escolhidas na inscrição."""
        if self.modalidade == self.ModalidadeParticipacao.AMBAS:
            return (
                (self.ModalidadeParticipacao.ONLINE, self.ModalidadeParticipacao.ONLINE.label),
                (self.ModalidadeParticipacao.PRESENCIAL, self.ModalidadeParticipacao.PRESENCIAL.label),
            )
        modalidade = self.ModalidadeParticipacao(self.modalidade)
        return ((modalidade.value, modalidade.label),)

    def aceita_modalidade(self, modalidade):
        """Confere se a modalidade escolhida está habilitada para a atividade."""
        return modalidade in {valor for valor, _ in self.modalidades_disponiveis}

    @property
    def local_url(self):
        """Retorna um link informado no local ou monta uma busca pelo endereço."""
        link_informado = re.search(r"https?://[^\s]+", self.local or "", flags=re.IGNORECASE)
        if link_informado:
            return link_informado.group(0).rstrip(".,;)")
        return f"https://www.google.com/maps/search/?api=1&query={quote_plus(self.local or '')}"

    @property
    def local_texto(self):
        """Exibe uma chamada curta para links ou o endereço informado."""
        valor = self.local or ""
        link_informado = re.search(r"https?://[^\s]+", valor, flags=re.IGNORECASE)
        if link_informado:
            return "Abrir no Google Maps"
        return valor

    @property
    def acesso_evento_disponivel(self):
        """Libera o acesso somente durante o período do evento."""
        agora = timezone.now()
        return self.ativo and self.data_inicio <= agora <= self.data_fim

    @property
    def periodo_inscricoes_aberto(self):
        """Indica se alterações em inscrições ainda são permitidas."""
        agora = timezone.now()
        return (
            self.ativo
            and (self.inscricoes_inicio is None or self.inscricoes_inicio <= agora)
            and self.inscricoes_fim >= agora
        )

    @property
    def inscricoes_abertas(self):
        """Consulta a disponibilidade das programações nas modalidades aceitas."""
        if not self.periodo_inscricoes_aberto:
            return False
        modalidades_livres = {m for m, _ in self.modalidades_disponiveis if self.vagas_por_modalidade(m) > 0}
        if not modalidades_livres:
            return False
        programacoes = list(self.programacoes.all())
        # Atividades sem salas respeitam o período e a capacidade da modalidade.
        if not programacoes:
            return True
        turnos_livres = {}
        for programacao in programacoes:
            if self._vagas_programacao(programacao) > 0:
                turnos_livres.setdefault(programacao.modalidade, set()).add(programacao.turno)
        return any(
            {"manha", "tarde"}.issubset(turnos_livres.get(modalidade, set()))
            for modalidade in modalidades_livres
        )

    @property
    def submissoes_abertas(self):
        """Indica se a atividade aceita trabalhos neste momento."""
        agora = timezone.now()
        return bool(
            self.ativo
            and self.permite_submissao
            and self.inscricoes_fim >= agora
            and (self.inscricoes_inicio is None or self.inscricoes_inicio <= agora)
        )

    @property
    def vagas_restantes(self):
        return self.vagas_por_modalidade(self.ModalidadeParticipacao.PRESENCIAL)

    @property
    def vagas_online_restantes(self):
        return self.vagas_por_modalidade(self.ModalidadeParticipacao.ONLINE)

    def vagas_por_modalidade(self, modalidade, excluir_inscricao=None):
        """Desconta cada inscrição uma única vez, independentemente das salas."""
        capacidade = self.vagas_online if modalidade == self.ModalidadeParticipacao.ONLINE else self.vagas
        if not self.pk:
            return capacidade
        inscricoes_carregadas = getattr(self, "_prefetched_objects_cache", {}).get("inscricoes")
        if inscricoes_carregadas is not None:
            ocupacao = sum(
                1 for inscricao in inscricoes_carregadas
                if inscricao.modalidade == modalidade and inscricao.pk != excluir_inscricao
            )
        else:
            ocupacao = self.inscricoes.filter(modalidade=modalidade).exclude(pk=excluir_inscricao).count()
        return max(0, capacidade - ocupacao)

    @staticmethod
    def _vagas_programacao(programacao):
        return programacao.vagas_disponiveis
