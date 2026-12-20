import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models import LoginHistory, PasswordReset, User, UserSession, Organization
from security import mfa, secrets
from security.passwords import hash_password, validate_strength, verify_password
from security.tokens import REFRESH_DAYS, create_access_token, hash_token, new_opaque_token
from services import audit

logger = logging.getLogger(__name__)
MAX_FAILED = 5
LOCK_MINUTES = 15
RESET_MINUTES = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _unauth(msg: str = "Email yoki parol noto'g'ri") -> HTTPException:
    return HTTPException(401, msg)


async def _issue(session: AsyncSession, user: User, family_id: uuid.UUID, ip, ua) -> dict:
    raw, h = new_opaque_token()
    s = UserSession(user_id=user.id, family_id=family_id, token_hash=h, ip=ip,
                    user_agent=(ua or "")[:300], expires_at=_now() + timedelta(days=REFRESH_DAYS))
    session.add(s)
    await session.flush()
    return {"access_token": create_access_token(user.id, user.organization_id, user.role_code, s.id),
            "refresh_token": raw, "token_type": "bearer"}


async def login(session: AsyncSession, email: str, password: str, code: str | None, ip, ua) -> dict:
    email = email.strip().lower()
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()

    def log(ok: bool, reason: str | None):
        session.add(LoginHistory(user_id=user.id if user else None, email=email, success=ok, reason=reason, ip=ip))

    if user and user.locked_until and _aware(user.locked_until) > _now():
        log(False, "locked")
        await session.commit()
        raise HTTPException(423, "Hisob vaqtincha bloklangan. Keyinroq urinib ko'ring")

    ok = verify_password(password, user.password_hash if user else None)
    if user and ok and user.is_active and user.organization_id is not None:
        org = await session.get(Organization, user.organization_id)
        if org is None or org.status != "active":
            log(False, "org_blocked")
            await session.commit()
            raise HTTPException(403, "Tashkilot bloklangan. Administrator bilan bog'laning")
    if not user or not ok or not user.is_active:
        if user:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILED:
                user.locked_until = _now() + timedelta(minutes=LOCK_MINUTES)
                user.failed_logins = 0
        log(False, "bad_credentials" if not user or not ok else "inactive")
        await session.commit()
        raise _unauth()

    if user.mfa_enabled:
        if not code:
            log(False, "mfa_required")
            await session.commit()
            raise HTTPException(401, "mfa_required")
        try:
            code_ok = mfa.verify_code(secrets.decrypt(user.mfa_secret), code)
        except ValueError:     # SECRET_KEY o'zgargan: 500 emas, aniq xabar va jurnal
            logger.error("MFA siri ochilmadi (user=%s): SECRET_KEY/SECRET_KEY_PREVIOUS ni tekshiring", user.id)
            log(False, "mfa_unreadable")
            await session.commit()
            raise HTTPException(401, "Tasdiqlash kodini tekshirib bo'lmadi. Administratorga murojaat qiling")
        if not code_ok:
            user.failed_logins += 1
            log(False, "bad_mfa")
            await session.commit()
            raise _unauth("Tasdiqlash kodi noto'g'ri")

    user.failed_logins = 0
    user.locked_until = None
    log(True, None)
    tokens = await _issue(session, user, uuid.uuid4(), ip, ua)
    audit.record(session, action="auth.login", actor_id=user.id, org_id=user.organization_id, ip=ip)
    await session.commit()
    return tokens


async def refresh(session: AsyncSession, raw: str, ip, ua) -> dict:
    s = (await session.execute(select(UserSession).where(UserSession.token_hash == hash_token(raw)))).scalar_one_or_none()
    if not s:
        raise _unauth("Sessiya yaroqsiz")
    if s.used or s.revoked:
        # Ishlatilgan token qayta keldi: o'g'irlangan bo'lishi mumkin -> butun zanjir bekor qilinadi
        await session.execute(update(UserSession).where(UserSession.family_id == s.family_id).values(revoked=True))
        await session.commit()
        raise _unauth("Sessiya yaroqsiz")
    if _aware(s.expires_at) < _now():
        raise _unauth("Sessiya muddati tugagan")
    user = await session.get(User, s.user_id)
    if not user or not user.is_active:
        raise _unauth("Sessiya yaroqsiz")
    s.used = True
    tokens = await _issue(session, user, s.family_id, ip, ua)
    await session.commit()
    return tokens


async def revoke_session(session: AsyncSession, user_id: uuid.UUID, sid: uuid.UUID) -> None:
    s = await session.get(UserSession, sid)
    if s and s.user_id == user_id:
        await session.execute(update(UserSession).where(UserSession.family_id == s.family_id).values(revoked=True))
        await session.commit()


async def revoke_all(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(update(UserSession).where(UserSession.user_id == user_id).values(revoked=True))


async def request_reset(session: AsyncSession, email: str) -> str | None:
    """Reset tokenini yaratadi va qaytaradi. Yuborish chaqiruvchi zimmasida (email xizmati ulanishi kerak)."""
    user = (await session.execute(select(User).where(User.email == email.strip().lower()))).scalar_one_or_none()
    if not user or not user.is_active:
        return None
    raw, h = new_opaque_token()
    session.add(PasswordReset(user_id=user.id, token_hash=h, expires_at=_now() + timedelta(minutes=RESET_MINUTES)))
    await session.commit()
    return raw


async def confirm_reset(session: AsyncSession, raw: str, new_password: str) -> None:
    if (err := validate_strength(new_password)):
        raise HTTPException(422, err)
    r = (await session.execute(select(PasswordReset).where(PasswordReset.token_hash == hash_token(raw)))).scalar_one_or_none()
    if not r or r.used or _aware(r.expires_at) < _now():
        raise HTTPException(400, "Havola yaroqsiz yoki muddati tugagan")
    user = await session.get(User, r.user_id)
    user.password_hash = hash_password(new_password)
    user.failed_logins = 0
    user.locked_until = None
    r.used = True
    await revoke_all(session, user.id)
    audit.record(session, action="auth.password_reset", actor_id=user.id, org_id=user.organization_id, ip=None)
    await session.commit()
