"""Maxfiy qiymatlarni (MFA sirlari) bazada shifrlangan holda saqlash: Fernet (AES-128-CBC + HMAC).
Kalit SECRET_KEY dan olinadi. Kalitni aylantirish: yangisini SECRET_KEY ga, eskisini SECRET_KEY_PREVIOUS ga qo'ying (ikkalasi bilan ochiladi,
yangi yozuvlar yangisi bilan shifrlanadi), keyin barcha sirlar qayta yozilgach eskisini olib tashlang."""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from config import settings

PREFIX = "enc1:"


def _f(secret: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(("mfa|" + secret).encode()).digest()))


def _fernet() -> MultiFernet:
    keys = [_f(settings.secret_key)]
    if settings.secret_key_previous:
        keys.append(_f(settings.secret_key_previous))
    return MultiFernet(keys)          # shifrlash birinchi kalit bilan, ochish hammasi bilan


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


def needs_rewrap(stored: str) -> bool:
    """Eski kalit bilan shifrlangan bo'lsa True (yangi kalit bilan qayta yozish kerak)."""
    if not stored.startswith(PREFIX):
        return True
    try:
        _f(settings.secret_key).decrypt(stored[len(PREFIX):].encode())
        return False
    except InvalidToken:
        return True
