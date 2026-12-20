import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from dependencies import client_ip, require_permission
from models import User
from schemas.auth import UserCreate, UserOut, UserUpdate
from security.passwords import hash_password, validate_strength
from security.permissions import ROLE_PERMISSIONS
from services import audit
from services.auth import revoke_all

router = APIRouter(prefix="/users", tags=["users"])


async def _scoped(session: AsyncSession, actor: User, user_id: uuid.UUID) -> User:
    u = await session.get(User, user_id)
    # Boshqa tashkilot foydalanuvchisi "mavjud emas" kabi ko'rinadi
    if not u or (actor.role_code != "super_admin" and u.organization_id != actor.organization_id):
        raise HTTPException(404, "Foydalanuvchi topilmadi")
    return u


def _check_role_grant(actor: User, role_code: str) -> None:
    if role_code not in ROLE_PERMISSIONS:
        raise HTTPException(422, "Noma'lum rol")
    if role_code == "super_admin" and actor.role_code != "super_admin":
        raise HTTPException(403, "Super Admin rolini faqat Super Admin bera oladi")


@router.get("", response_model=list[UserOut])
async def list_users(actor: User = Depends(require_permission("users.read")), session: AsyncSession = Depends(get_session)):
    q = select(User).order_by(User.email)
    if actor.role_code != "super_admin":
        q = q.where(User.organization_id == actor.organization_id)
    return (await session.execute(q)).scalars().all()


@router.post("", response_model=UserOut, status_code=201)
async def create_user(body: UserCreate, request: Request, actor: User = Depends(require_permission("users.write")),
                      session: AsyncSession = Depends(get_session)):
    _check_role_grant(actor, body.role_code)
    if (err := validate_strength(body.password)):
        raise HTTPException(422, err)
    org = actor.organization_id if actor.role_code != "super_admin" else body.organization_id
    if body.role_code != "super_admin" and org is None:
        raise HTTPException(422, "Tashkilot ko'rsatilishi kerak")
    email = body.email.lower()
    if (await session.execute(select(User).where(User.email == email))).scalar_one_or_none():
        raise HTTPException(409, "Bu email band")
    u = User(email=email, password_hash=hash_password(body.password), full_name=body.full_name,
             role_code=body.role_code, organization_id=org)
    session.add(u)
    await session.flush()
    audit.record(session, action="user.create", actor_id=actor.id, org_id=org, ip=client_ip(request),
                 entity="user", entity_id=str(u.id), after={"email": email, "role": body.role_code})
    await session.commit()
    return u


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(user_id: uuid.UUID, body: UserUpdate, request: Request,
                      actor: User = Depends(require_permission("users.write")),
                      session: AsyncSession = Depends(get_session)):
    u = await _scoped(session, actor, user_id)
    before = {"role": u.role_code, "is_active": u.is_active, "full_name": u.full_name}
    if body.role_code is not None:
        _check_role_grant(actor, body.role_code)
        u.role_code = body.role_code
    if body.full_name is not None:
        u.full_name = body.full_name
    if body.is_active is not None:
        if u.id == actor.id and not body.is_active:
            raise HTTPException(400, "O'zingizni bloklab bo'lmaydi")
        u.is_active = body.is_active
        if not body.is_active:
            await revoke_all(session, u.id)  # bloklangan foydalanuvchi sessiyalari darhol bekor
    audit.record(session, action="user.update", actor_id=actor.id, org_id=u.organization_id, ip=client_ip(request),
                 entity="user", entity_id=str(u.id), before=before,
                 after={"role": u.role_code, "is_active": u.is_active, "full_name": u.full_name})
    await session.commit()
    return u
