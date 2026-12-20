import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_session
from dependencies import client_ip, current_user
from models import User
from schemas.auth import ForgotIn, LoginIn, MfaCodeIn, RefreshIn, ResetIn, TokenOut, MeOut, UserOut
from security import mfa, secrets
from security.ratelimit import limit_login, limit_sensitive
from security.permissions import ROLE_PERMISSIONS
from services import auth as svc

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger(__name__)


@router.post("/login", response_model=TokenOut, dependencies=[Depends(limit_login)])
async def login(body: LoginIn, request: Request, session: AsyncSession = Depends(get_session)):
    return await svc.login(session, body.email, body.password, body.code, client_ip(request),
                           request.headers.get("user-agent"))


@router.post("/refresh", response_model=TokenOut)
async def refresh(body: RefreshIn, request: Request, session: AsyncSession = Depends(get_session)):
    return await svc.refresh(session, body.refresh_token, client_ip(request), request.headers.get("user-agent"))


@router.post("/logout", status_code=204)
async def logout(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    await svc.revoke_session(session, user.id, user._sid)


@router.post("/password/forgot", status_code=202, dependencies=[Depends(limit_sensitive)])
async def forgot(body: ForgotIn, session: AsyncSession = Depends(get_session)):
    token = await svc.request_reset(session, body.email)
    if token and settings.app_env == "development":
        # Email xizmati ulanmagan: faqat dev muhitida logga yoziladi. Productionda email provayder kerak.
        log.warning("DEV parol tiklash tokeni (%s): %s", body.email, token)
    return {"detail": "Agar bunday email mavjud bo'lsa, tiklash havolasi yuboriladi"}


@router.post("/password/reset", status_code=204, dependencies=[Depends(limit_sensitive)])
async def reset(body: ResetIn, session: AsyncSession = Depends(get_session)):
    await svc.confirm_reset(session, body.token, body.new_password)


@router.post("/mfa/setup")
async def mfa_setup(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    secret = mfa.new_secret()
    user.mfa_secret, user.mfa_enabled = secrets.encrypt(secret), False
    await session.commit()
    return {"secret": secret, "otpauth_uri": mfa.provisioning_uri(secret, user.email)}


@router.post("/mfa/verify", status_code=204, dependencies=[Depends(limit_sensitive)])
async def mfa_verify(body: MfaCodeIn, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    from fastapi import HTTPException
    try:
        valid = bool(user.mfa_secret) and mfa.verify_code(secrets.decrypt(user.mfa_secret), body.code)
    except ValueError:
        raise HTTPException(409, "MFA sirini o'qib bo'lmadi: MFA ni qayta sozlang")
    if not valid:
        raise HTTPException(400, "Kod noto'g'ri")
    user.mfa_enabled = True
    await session.commit()


@router.get("/me", response_model=MeOut)
async def me(user: User = Depends(current_user)):
    out = MeOut.model_validate(user)
    out.permissions = sorted(ROLE_PERMISSIONS.get(user.role_code, set()))
    return out
