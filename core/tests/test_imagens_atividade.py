from io import BytesIO, StringIO
from unittest.mock import patch

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from core.forms.atividade_form import AtividadeForm
from core.models import Atividade
from core.services.imagens_atividade import otimizar_imagem_atividade


def upload(size=(2560, 1440), mode="RGB", color="blue", formato="PNG", exif=None):
    buffer = BytesIO()
    image = Image.new(mode, size, color)
    image.save(buffer, formato, **({"exif": exif} if exif else {}))
    return SimpleUploadedFile(f"evento.{formato.lower()}", buffer.getvalue())


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class ImagensAtividadeTests(TestCase):
    def test_imagem_redimensionada_sem_recortes(self):
        result = otimizar_imagem_atividade(upload(), "imagem")
        with Image.open(result) as image:
            self.assertEqual(image.format, "WEBP")
            self.assertEqual(image.size, (1280, 720))
        self.assertLessEqual(result.size, 300 * 1024)

    def test_logo_preserva_proporcoes_e_transparencia(self):
        result = otimizar_imagem_atividade(upload((800, 400), "RGBA", (255, 0, 0, 0)), "logo")
        with Image.open(result) as image:
            self.assertEqual(image.size, (320, 160))
            self.assertEqual(image.getpixel((0, 0))[3], 0)
        self.assertLessEqual(result.size, 100 * 1024)

    def test_imagem_pequena_nao_e_ampliada(self):
        result = otimizar_imagem_atividade(upload((64, 32)), "imagem")
        with Image.open(result) as image:
            self.assertEqual(image.size, (64, 32))

    def test_orientacao_da_foto_e_respeitada(self):
        exif = Image.Exif()
        exif[274] = 6
        result = otimizar_imagem_atividade(upload((800, 400), formato="JPEG", exif=exif), "imagem")
        with Image.open(result) as image:
            self.assertEqual(image.size, (360, 720))

    def test_foto_detalhada_respeita_tamanho_final(self):
        from random import Random
        buffer = BytesIO()
        Image.frombytes("RGB", (1600, 900), Random(0).randbytes(1600 * 900 * 3)).save(buffer, "PNG")
        result = otimizar_imagem_atividade(SimpleUploadedFile("foto.png", buffer.getvalue()), "imagem")
        self.assertLessEqual(result.size, 300 * 1024)

    def test_salvar_otimiza_apenas_imagens_novas(self):
        now = timezone.now()
        atividade = Atividade.objects.create(
            titulo="Teste", data_inicio=now, data_fim=now, inscricoes_fim=now,
            imagem=upload(), logo=upload((800, 400), "RGBA", (255, 0, 0, 128)),
        )
        atividade.refresh_from_db()
        self.assertTrue(atividade.imagem.name.endswith(".webp"))
        self.assertTrue(atividade.logo.name.endswith(".webp"))
        with Image.open(atividade.imagem) as image:
            self.assertEqual(image.size, (1280, 720))
        with patch("core.services.imagens_atividade.otimizar_imagem_atividade") as optimize:
            atividade.titulo = "Atualizado"
            atividade.save()
            optimize.assert_not_called()

    def test_limites_de_envio_por_campo(self):
        for campo, limite in (("imagem", 2), ("logo", 1), ("arquivo_programacao", 10)):
            for extra in (0, 1):
                with self.subTest(campo=campo, extra=extra):
                    arquivo = upload((10, 10))
                    arquivo.size = limite * 1024 * 1024 + extra
                    form = AtividadeForm(data={}, files={campo: arquivo})
                    form.is_valid()
                    self.assertEqual(campo in form.errors, bool(extra))
                    self.assertIn(f"{limite} MB por arquivo", form.fields[campo].help_text)

    def test_comando_simula_sem_alterar_arquivo(self):
        from django.core.management import call_command
        now = timezone.now()
        atividade = Atividade.objects.create(titulo="Legado", data_inicio=now, data_fim=now, inscricoes_fim=now)
        atividade.imagem.save("legado.png", upload(), save=False)
        original = atividade.imagem.name
        Atividade.objects.filter(pk=atividade.pk).update(imagem=original)
        call_command("otimizar_imagens_atividades", stdout=StringIO())
        atividade.refresh_from_db()
        self.assertEqual(atividade.imagem.name, original)

    def test_comando_otimiza_legado_preservando_original(self):
        from django.core.management import call_command
        now = timezone.now()
        atividade = Atividade.objects.create(titulo="Legado", data_inicio=now, data_fim=now, inscricoes_fim=now)
        atividade.imagem.save("legado.png", upload(), save=False)
        original = atividade.imagem.name
        Atividade.objects.filter(pk=atividade.pk).update(imagem=original)
        call_command("otimizar_imagens_atividades", aplicar=True, stdout=StringIO())
        atividade.refresh_from_db()
        self.assertTrue(atividade.imagem.name.endswith(".webp"))
        self.assertTrue(atividade.imagem.storage.exists(original))
        output = StringIO()
        call_command("otimizar_imagens_atividades", aplicar=True, stdout=output)
        self.assertIn("0 arquivo(s)", output.getvalue())
