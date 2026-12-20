"""Super Admin paneli: tashkilotlar, global qurilmalar, tizim holati. Faqat `super_admin` roli (tashkilotga bog'lanmagan)."""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_session
from dependencies import client_ip, require_permission
from models import Device, GpsPoint, Organization, RawPacket, User, UserSession, Vehicle
from security.passwords import hash_password, validate_strength
from services import audit

router = APIRouter(prefix="/admin", tags=["admin"])


class OrgCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    admin_email: EmailStr
    admin_full_name: str = Field(min_length=2, max_length=200)
    admin_password: str


class OrgUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=200)
    status: str | None = Field(None, pattern="^(active|blocked)$")


def _iso(d: datetime | None) -> str | None:
    return None if d is None else (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat()


async def _count(session: AsyncSession, model, col, ids: list[uuid.UUID], *where) -> dict[uuid.UUID, int]:
    if not ids:
        return {}
    q = select(col, func.count()).where(col.in_(ids), *where).group_by(col)
    return {k: n for k, n in (await session.execute(q)).all()}


async def _org_rows(session: AsyncSession, orgs: list[Organization]) -> list[dict]:
    ids = [o.id for o in orgs]
    users = await _count(session, User, User.organization_id, ids)
    veh = await _count(session, Vehicle, Vehicle.organization_id, ids, Vehicle.archived_at.is_(None))
    dev = await _count(session, Device, Device.organization_id, ids, Device.archived_at.is_(None))
    seen = {}
    if ids:
        seen = dict((await session.execute(select(Device.organization_id, func.max(Device.last_seen_at)).where(Device.organization_id.in_(ids))
                                           .group_by(Device.organization_id))).all())
    return [{"id": str(o.id), "name": o.name, "status": o.status, "created_at": _iso(o.created_at), "users": users.get(o.id, 0),
             "vehicles": veh.get(o.id, 0), "devices": dev.get(o.id, 0), "last_device_seen": _iso(seen.get(o.id))} for o in orgs]


@router.get("/organizations")
async def organizations(user: User = Depends(require_permission("organizations.read")), session: AsyncSession = Depends(get_session)):
    orgs = (await session.execute(select(Organization).order_by(Organization.name))).scalars().all()
    return {"items": await _org_rows(session, list(orgs))}


@router.post("/organizations", status_code=201)
async def create_organization(body: OrgCreate, request: Request, user: User = Depends(require_permission("organizations.write")),
                              session: AsyncSession = Depends(get_session)):
    name, email = body.name.strip(), body.admin_email.lower()
    if (err := validate_strength(body.admin_password)):
        raise HTTPException(422, err)
    if (await session.execute(select(Organization).where(func.lower(Organization.name) == name.lower()))).scalar_one_or_none():
        raise HTTPException(409, "Bunday nomli tashkilot mavjud")
    if (await session.execute(select(User).where(User.email == email))).scalar_one_or_none():
        raise HTTPException(409, "Bu email band")
    org = Organization(name=name)
    session.add(org)
    await session.flush()
    admin = User(email=email, password_hash=hash_password(body.admin_password), full_name=body.admin_full_name.strip(),
                 role_code="org_admin", organization_id=org.id)
    session.add(admin)
    await session.flush()
    audit.record(session, action="organization.create", actor_id=user.id, org_id=org.id, ip=client_ip(request), entity="organization",
                 entity_id=str(org.id), after={"name": name, "admin_email": email})
    await session.commit()
    return (await _org_rows(session, [org]))[0]


@router.patch("/organizations/{org_id}")
async def update_organization(org_id: uuid.UUID, body: OrgUpdate, request: Request,
                              user: User = Depends(require_permission("organizations.write")), session: AsyncSession = Depends(get_session)):
    org = await session.get(Organization, org_id)
    if org is None:
        raise HTTPException(404, "Tashkilot topilmadi")
    before = {"name": org.name, "status": org.status}
    if body.name is not None:
        dup = (await session.execute(select(Organization).where(func.lower(Organization.name) == body.name.strip().lower(), Organization.id != org_id))).scalar_one_or_none()
        if dup:
            raise HTTPException(409, "Bunday nomli tashkilot mavjud")
        org.name = body.name.strip()
    if body.status is not None and body.status != org.status:
        org.status = body.status
        if body.status == "blocked":      # bloklanganda barcha faol sessiyalar darhol bekor qilinadi
            ids = select(User.id).where(User.organization_id == org_id)
            await session.execute(update(UserSession).where(UserSession.user_id.in_(ids)).values(revoked=True))
    audit.record(session, action="organization.update", actor_id=user.id, org_id=org_id, ip=client_ip(request), entity="organization",
                 entity_id=str(org_id), before=before, after={"name": org.name, "status": org.status})
    await session.commit()
    return (await _org_rows(session, [org]))[0]


@router.get("/devices")
async def devices(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200), q: str | None = None,
                  user: User = Depends(require_permission("organizations.read")), session: AsyncSession = Depends(get_session)):
    base = select(Device, Organization.name).join(Organization, Organization.id == Device.organization_id)
    if q:
        base = base.where(Device.imei.contains(q.strip()))
    total = (await session.execute(select(func.count()).select_from(base.order_by(None).subquery()))).scalar_one()
    rows = (await session.execute(base.order_by(Device.last_seen_at.desc().nullslast(), Device.imei).limit(page_size).offset((page - 1) * page_size))).all()
    return {"total": total, "items": [{"id": str(d.id), "imei": d.imei, "organization": name, "protocol": d.protocol, "status": d.status,
                                        "attached": d.vehicle_id is not None, "last_seen_at": _iso(d.last_seen_at), "archived": d.archived_at is not None}
                                       for d, name in rows]}


@router.get("/system")
async def system(user: User = Depends(require_permission("system.read")), session: AsyncSession = Depends(get_session)):
    now = datetime.now(timezone.utc)
    day = now - timedelta(hours=24)
    online = now - timedelta(minutes=5)
    c = lambda q: session.scalar(q)  # noqa: E731
    packets = (await session.execute(select(RawPacket.result, func.count()).where(RawPacket.received_at >= day).group_by(RawPacket.result))).all()
    return {
        "time": now.isoformat(), "env": settings.app_env, "database": session.bind.dialect.name, "live_bus": settings.live_bus,
        "protocols_enabled": [p.strip() for p in settings.gateway_enabled_protocols.split(",") if p.strip()],
        "organizations": await c(select(func.count()).select_from(Organization)),
        "organizations_blocked": await c(select(func.count()).select_from(Organization).where(Organization.status != "active")),
        "users": await c(select(func.count()).select_from(User)),
        "vehicles": await c(select(func.count()).select_from(Vehicle).where(Vehicle.archived_at.is_(None))),
        "devices": await c(select(func.count()).select_from(Device).where(Device.archived_at.is_(None))),
        "devices_online_5m": await c(select(func.count()).select_from(Device).where(Device.last_seen_at >= online)),
        "gps_points_24h": await c(select(func.count()).select_from(GpsPoint).where(GpsPoint.received_at >= day)),
        "packets_24h": {r: n for r, n in packets},
        "note": "Bu ko'rsatkichlar bazadan olinadi; server resurslari (CPU/RAM) va alohida jarayonlar (gateway, ishchilar) monitoringi hali yo'q",
    }
