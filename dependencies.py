import uuid
from collections.abc import AsyncIterator

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_session, set_tenant
from security.netutil import resolve_client_ip
from models import Organization, User, UserSession
from security.permissions import has_permission
from security.tokens import decode_access_token

bearer = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str | None:
    peer = request.client.host if request.client else None
    return resolve_client_ip(peer, request.headers.get("x-forwarded-for"), settings.trusted_proxies)


async def resolve_user(session: AsyncSession, token: str) -> tuple[User, uuid.UUID, dict]:
    """Access token -> (user, session_id, claims). Yaroqsiz bo'lsa HTTPException(401)."""
    try:
        data = decode_access_token(token)
        user_id, sid = uuid.UUID(data["sub"]), uuid.UUID(data["sid"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Token yaroqsiz yoki muddati tugagan")
    s = await session.get(UserSession, sid)
    user = await session.get(User, user_id)
    if not s or s.revoked or s.user_id != user_id or not user or not user.is_active:
        raise HTTPException(401, "Sessiya bekor qilingan")
    if user.organization_id is not None:
        org = await session.get(Organization, user.organization_id)
        if org is None or org.status != "active":
            raise HTTPException(403, "Tashkilot bloklangan. Administrator bilan bog'laning")
    return user, sid, data


async def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                       session: AsyncSession = Depends(get_session)) -> User:
    if not creds:
        raise HTTPException(401, "Autentifikatsiya talab qilinadi")
    user, sid, _ = await resolve_user(session, creds.credentials)
    # PostgreSQL RLS: tashkilot foydalanuvchisi faqat o'z tashkilotini ko'radi; Super Admin (tashkilotsiz) hamma tashkilotni
    await set_tenant(session, user.organization_id, bypass=user.organization_id is None and user.role_code == "super_admin")
    user._sid = sid  # type: ignore[attr-defined]
    return user


def require_permission(perm: str):
    async def dep(user: User = Depends(current_user)) -> User:
        if not has_permission(user.role_code, perm):
            raise HTTPException(403, "Bu amal uchun ruxsat yo'q")
        return user
    return dep
