"""Otimização das imagens exibidas nos cards e inscrições."""
from io import BytesIO
from pathlib import Path

from django.core.files.base import ContentFile
from PIL import Image, ImageOps


CONFIGURACOES_IMAGENS = {
    "imagem": {"dimensoes": (1280, 720), "tamanho_maximo": 300 * 1024},
    "logo": {"dimensoes": (320, 320), "tamanho_maximo": 100 * 1024},
}


def otimizar_imagem_atividade(arquivo, campo):
    """Gera WebP leve, sem recortar, ampliar ou remover a transparência."""
    config = CONFIGURACOES_IMAGENS[campo]
    arquivo.seek(0)
    with Image.open(arquivo) as original:
        imagem = ImageOps.exif_transpose(original)
        transparente = "A" in imagem.getbands() or "transparency" in imagem.info
        imagem = imagem.convert("RGBA" if transparente else "RGB")
        imagem.thumbnail(config["dimensoes"], Image.Resampling.LANCZOS)
        while True:
            for qualidade in (85, 80, 75, 70, 65, 60):
                buffer = BytesIO()
                imagem.save(buffer, "WEBP", quality=qualidade, method=6)
                if buffer.tell() <= config["tamanho_maximo"]:
                    nome = f"{Path(arquivo.name).stem[:60]}.webp"
                    return ContentFile(buffer.getvalue(), name=nome)
            # Imagens muito detalhadas podem exigir dimensões menores.
            imagem = imagem.resize(
                (max(1, int(imagem.width * 0.85)), max(1, int(imagem.height * 0.85))),
                Image.Resampling.LANCZOS,
            )
