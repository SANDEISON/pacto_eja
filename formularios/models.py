from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Formulario(models.Model):
    class Tipo(models.TextChoices):
        INSCRICAO = "inscricao", "Inscrição"
        SUBMISSAO = "submissao", "Submissão"
        AVALIACAO = "avaliacao", "Avaliação"
    titulo = models.CharField(max_length=200)
    descricao = models.TextField(blank=True)
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    criado_em = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.titulo


class VersaoFormulario(models.Model):
    formulario = models.ForeignKey(Formulario, on_delete=models.PROTECT, related_name="versoes")
    numero = models.PositiveIntegerField(default=1)
    publicada = models.BooleanField(default=False)
    estrutura = models.JSONField(default=list)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("formulario", "numero"), name="formulario_numero_unico")]

    def __str__(self):
        return f"{self.formulario} — versão {self.numero}"

    def clean(self):
        from .schema import validar_estrutura
        validar_estrutura(self.estrutura)
        if self.pk:
            anterior = type(self).objects.get(pk=self.pk)
            if anterior.publicada and (anterior.estrutura != self.estrutura or not self.publicada or anterior.formulario_id != self.formulario_id or anterior.numero != self.numero):
                raise ValidationError("Uma versão publicada é imutável. Crie uma nova versão.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class RespostaFormulario(models.Model):
    versao = models.ForeignKey(VersaoFormulario, on_delete=models.PROTECT, related_name="respostas")
    respondente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    enviada = models.BooleanField(default=False)
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)


class RespostaItem(models.Model):
    resposta = models.ForeignKey(RespostaFormulario, on_delete=models.CASCADE, related_name="itens")
    chave = models.CharField(max_length=80)
    valor = models.JSONField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("resposta", "chave"), name="resposta_chave_unica")]


class ArquivoResposta(models.Model):
    item = models.OneToOneField(RespostaItem, on_delete=models.CASCADE, related_name="anexo")
    arquivo = models.FileField(upload_to="formularios/%Y/%m/")


class ImagemFormulario(models.Model):
    arquivo = models.ImageField(upload_to="formularios/imagens/%Y/%m/")
    enviada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    criada_em = models.DateTimeField(auto_now_add=True)
