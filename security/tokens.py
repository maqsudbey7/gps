import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from config import settings

ACCESS_MINUTES = 15
REFRESH_DAYS = 14
ALG = "HS256"


def create_access_token(user_id: uuid.UUID, org_id: uuid.UUID | None, role: str, sid: uuid.UUID) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "org": str(org_id) if org_id else None, "role": role,
               "sid": str(sid), "iat": now, "exp": now + timedelta(minutes=ACCESS_MINUTES), "typ": "access"}
    return jwt.encode(payload, settings.secret_key, algorithm=ALG)


def decode_access_token(token: str) -> dict:
    data = jwt.decode(token, settings.secret_key, algorithms=[ALG], options={"require": ["exp", "sub"]})
    if data.get("typ") != "access":
        raise jwt.InvalidTokenError("noto'g'ri token turi")
    return data


def new_opaque_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(48)
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()
