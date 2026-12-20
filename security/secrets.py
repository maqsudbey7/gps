"""Maxfiy qiymatlarni (MFA sirlari) bazada shifrlangan holda saqlash: Fernet (AES-128-CBC + HMAC), kalit SECRET_KEY dan olinadi."""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from config import settings

PREFIX = "enc1:"


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(("mfa|" + settings.secret_key).encode()).digest())
    return Fernet(key)


def encrypt(plain: str) -> str:
    return PREFIX + _fernet().encrypt(plain.encode()).decode()


def decrypt(stored: str) -> str:
    """Eski (shifrlanmagan) qiymatlar ham o'qiladi: migratsiya davrida kirish buzilmasin."""
    if not stored.startswith(PREFIX):
        return stored
    try:
        return _fernet().decrypt(stored[len(PREFIX):].encode()).decode()
    except InvalidToken:
        raise ValueError("MFA siri shifrini ochib bo'lmadi (SECRET_KEY o'zgargan bo'lishi mumkin)")
