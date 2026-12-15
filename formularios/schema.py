import re
from urllib.parse import urlparse
from django.core.exceptions import ValidationError

TIPOS = {
    "texto_curto": "Resposta curta", "paragrafo": "Parágrafo",
    "multipla_escolha": "Múltipla escolha", "caixas_selecao": "Caixas de seleção",
    "lista_suspensa": "Lista suspensa", "escala_linear": "Escala linear",
    "grade_multipla_escolha": "Grade de múltipla escolha",
    "grade_caixas_selecao": "Grade de caixas de seleção", "arquivo": "Upload de arquivo",
    "data": "Data", "horario": "Horário", "duracao": "Duração",
    "secao": "Seção", "titulo": "Título e descrição", "imagem": "Imagem", "video": "Vídeo",
}
SELECAO = {"multipla_escolha", "caixas_selecao", "lista_suspensa", "grade_multipla_escolha", "grade_caixas_selecao"}
INFORMATIVOS = {"secao", "titulo", "imagem", "video"}


def validar_estrutura(itens):
    if not isinstance(itens, list) or not itens or len(itens) > 200:
        raise ValidationError("Adicione entre 1 e 200 itens.")
    chaves = set()
    secoes = {i.get("chave") for i in itens if isinstance(i, dict) and i.get("tipo") == "secao"}
    for item in itens:
        if not isinstance(item, dict):
            raise ValidationError("Item inválido.")
        chave, tipo = item.get("chave", ""), item.get("tipo")
        if not isinstance(chave, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,69}", chave) or chave in chaves:
            raise ValidationError("Cada item precisa de um identificador único, com letras, números e sublinhado.")
        chaves.add(chave)
        if tipo not in TIPOS or not isinstance(item.get("titulo"), str) or not item["titulo"].strip():
            raise ValidationError("Informe o título e um tipo válido para cada item.")
        for nome in ("opcoes", "linhas"):
            valores = item.get(nome, [])
            if not isinstance(valores, list) or len(valores) > 100 or any(not isinstance(v, str) or not v.strip() or len(v) > 300 for v in valores) or len(set(valores)) != len(valores):
                raise ValidationError("Alternativas e linhas devem ser textos distintos (até 100).")
        if tipo in SELECAO and not item.get("opcoes"):
            raise ValidationError("Perguntas de seleção precisam de alternativas.")
        if tipo.startswith("grade_") and not item.get("linhas"):
            raise ValidationError("Informe as linhas da grade.")
        if tipo == "escala_linear":
            minimo, maximo = item.get("minimo", 1), item.get("maximo", 5)
            if type(minimo) is not int or type(maximo) is not int or minimo not in (0, 1) or not minimo < maximo <= 10:
                raise ValidationError("A escala deve começar em 0 ou 1 e terminar até 10.")
        if tipo == "imagem":
            if item.get("imagem_id"):
                from .models import ImagemFormulario
                if type(item["imagem_id"]) is not int or not ImagemFormulario.objects.filter(pk=item["imagem_id"]).exists():
                    raise ValidationError("Imagem não encontrada. Selecione o arquivo novamente.")
            elif item.get("url"):
                # Preserve images from forms created with external links.
                url = urlparse(item["url"])
                if url.scheme != "https" or not url.netloc:
                    raise ValidationError("Selecione uma imagem do computador ou use um link HTTPS válido.")
            else:
                raise ValidationError(f"Selecione uma imagem para o item «{item['titulo']}» e aguarde o envio terminar.")
        elif tipo == "video":
            url = urlparse(item.get("url", ""))
            if url.scheme != "https" or not url.netloc:
                raise ValidationError("Informe o link HTTPS do vídeo do YouTube.")
            if url.hostname not in {"www.youtube.com", "youtube.com", "youtu.be"}:
                raise ValidationError("Use um vídeo do YouTube.")
        destinos = item.get("destinos", {})
        if not isinstance(destinos, dict) or (destinos and tipo not in {"multipla_escolha", "lista_suspensa"}):
            raise ValidationError("Desvios são permitidos apenas na seleção única.")
        for opcao, destino in destinos.items():
            if opcao not in item.get("opcoes", []) or destino not in secoes | {"enviar"}:
                raise ValidationError("Destino ou alternativa de navegação inválidos.")
            if destino != "enviar" and next(n for n, x in enumerate(itens) if x["chave"] == destino) <= itens.index(item):
                raise ValidationError("A navegação deve avançar para uma seção posterior.")
