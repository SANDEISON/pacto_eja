from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models


class FuncaoEquipe(models.Model):
    nome = models.CharField("nome", max_length=100, unique=True)
    descricao = models.TextField("responsabilidades", blank=True)
    ativo = models.BooleanField("ativa", default=True)

    class Meta:
        db_table = "core_funcao_equipe"
        verbose_name = "função da equipe"
        verbose_name_plural = "funções da equipe"
        ordering = ("nome",)

    @property
    def situacao(self):
        return "Ativa" if self.ativo else "Inativa"

    def __str__(self):
        return self.nome


class EquipeEvento(models.Model):
    class Status(models.TextChoices):
        CONVIDADO = "convidado", "Convidado"
        CONFIRMADO = "confirmado", "Confirmado"
        CANCELADO = "cancelado", "Cancelado"

    atividade = models.ForeignKey("Atividade", verbose_name="evento", on_delete=models.PROTECT, related_name="equipe")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="pessoa", on_delete=models.PROTECT, related_name="equipes_eventos")
    funcao = models.ForeignKey(FuncaoEquipe, verbose_name="função", on_delete=models.PROTECT, related_name="membros")
    instituicao = models.CharField("instituição", max_length=180, blank=True)
    telefone = models.CharField("telefone de contato", max_length=20, blank=True,
        validators=[RegexValidator(r"^\+?[0-9()\s.-]{8,20}$", "Informe um telefone válido.")])
    status = models.CharField("status", max_length=12, choices=Status.choices, default=Status.CONVIDADO)
    observacoes = models.TextField("observações", blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_equipe_evento"
        verbose_name = "membro da equipe"
        verbose_name_plural = "equipes dos eventos"
        ordering = ("atividade__titulo", "usuario__first_name", "usuario__last_name", "pk")
        constraints = [models.UniqueConstraint(fields=("atividade", "usuario", "funcao"), name="unique_equipe_evento_usuario_funcao")]
        permissions = (("export_equipeevento", "Pode exportar relatório da equipe"),)

    @property
    def nome(self):
        educador = getattr(self.usuario, "educador", None)
        return (educador.nome_completo if educador else "") or self.usuario.get_full_name().strip() or self.usuario.email or f"Usuário #{self.usuario_id}"

    @property
    def telefone_contato(self):
        educador = getattr(self.usuario, "educador", None)
        return self.telefone or (educador.telefone if educador else "")

    def __str__(self):
        return f"{self.nome} - {self.funcao} - {self.atividade}"
