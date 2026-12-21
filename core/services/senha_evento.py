"""Cópia criptografada da senha temporária para consulta pela gestão."""
import base64

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings


def _fernet():
    # Chave dedicada a esta finalidade, derivada do segredo do ambiente.
    # Os fallbacks permitem ler dados durante a rotação de SECRET_KEY.
    chaves = [settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS]
    return MultiFernet([
        Fernet(base64.urlsafe_b64encode(HKDF(
            algorithm=hashes.SHA256(), length=32, salt=None,
            info=b"pacto-eja/senha-padrao-evento/v1",
        ).derive(chave.encode("utf-8"))))
        for chave in chaves
    ])


def criptografar_senha(senha):
    return _fernet().encrypt(senha.encode("utf-8")).decode("ascii")


def descriptografar_senha(valor):
    if not valor:
        return ""
    try:
        return _fernet().decrypt(valor.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeError):
        return ""
