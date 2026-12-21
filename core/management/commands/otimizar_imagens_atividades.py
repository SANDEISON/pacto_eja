from django.core.management.base import BaseCommand
from PIL import Image

from core.models import Atividade
from core.services.imagens_atividade import CONFIGURACOES_IMAGENS, otimizar_imagem_atividade


class Command(BaseCommand):
    help = "Otimiza imagens e logos existentes; use --aplicar para salvar. Preserva os arquivos originais."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true")

    def handle(self, *args, **options):
        antes = depois = total = erros = 0
        for atividade in Atividade.objects.only("pk", "imagem", "logo").iterator():
            for campo, config in CONFIGURACOES_IMAGENS.items():
                arquivo = getattr(atividade, campo)
                if not arquivo:
                    continue
                try:
                    tamanho = arquivo.size
                    with arquivo.open("rb"):
                        with Image.open(arquivo) as imagem:
                            pronto = (
                                imagem.format == "WEBP"
                                and imagem.width <= config["dimensoes"][0]
                                and imagem.height <= config["dimensoes"][1]
                                and tamanho <= config["tamanho_maximo"]
                            )
                        if pronto:
                            continue
                        arquivo.seek(0)
                        otimizado = otimizar_imagem_atividade(arquivo, campo)
                    antes += tamanho
                    depois += otimizado.size
                    total += 1
                    if options["aplicar"]:
                        arquivo.save(otimizado.name, otimizado, save=False)
                        atividade.save(update_fields=(campo,))
                except (OSError, ValueError, Image.DecompressionBombError) as exc:
                    erros += 1
                    self.stderr.write(f"Atividade {atividade.pk}, {campo}: {exc}")
        modo = "Otimização" if options["aplicar"] else "Simulação"
        self.stdout.write(f"{modo}: {total} arquivo(s), {antes / 1024:.1f} KB para {depois / 1024:.1f} KB; erros: {erros}.")
