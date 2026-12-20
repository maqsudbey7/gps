from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_ph = PasswordHasher()
# Foydalanuvchi mavjud bo'lmaganda ham bir xil vaqt sarflash uchun (timing orqali email aniqlashga qarshi)
_DUMMY = _ph.hash("dummy-password")


def hash_password(p: str) -> str:
    return _ph.hash(p)


def verify_password(p: str, h: str | None) -> bool:
    try:
        return _ph.verify(h or _DUMMY, p) and h is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def validate_strength(p: str) -> str | None:
    if len(p) < 10:
        return "Parol kamida 10 ta belgidan iborat bo'lishi kerak"
    if p.lower() == p or p.upper() == p or not any(c.isdigit() for c in p):
        return "Parolda katta va kichik harf hamda raqam bo'lishi kerak"
    return None
