import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from dependencies import client_ip, require_permission
from models import Device, SimCard, User
from schemas.devices import SimCreate, SimOut, SimUpdate
from schemas.fleet import Page
from services import audit, fleet

router = APIRouter(prefix="/sim-cards", tags=["sim-cards"])
DUP = "Bu telefon raqami yoki ICCID allaqachon mavjud"


def _snap(s: SimCard) -> dict:
    return {c: str(getattr(s, c)) if getattr(s, c) is not None else None
            for c in ("phone", "iccid", "operator", "tariff", "status", "activated_on", "expires_on", "note")}


async def _enrich(session: AsyncSession, sims: list[SimCard]) -> list[SimOut]:
    ids = [s.id for s in sims]
    devs = {d.sim_card_id: d for d in (await session.execute(select(Device).where(Device.sim_card_id.in_(ids)))).scalars()} if ids else {}
    out = []
    for s in sims:
        o = SimOut.model_validate(s)
        d = devs.get(s.id)
        o.device_id, o.device_imei = (d.id, d.imei) if d else (None, None)
        out.append(o)
    return out


async def _get(session: AsyncSession, org: uuid.UUID, sid: uuid.UUID) -> SimCard:
    s = await session.get(SimCard, sid)
    if not s or s.organization_id != org:
        raise HTTPException(404, "SIM-karta topilmadi")
    return s


@router.get("", response_model=Page)
async def list_sims(q: str | None = None, status: str | None = None, free: bool | None = None, archived: bool = False,
                    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                    user: User = Depends(require_permission("sim_cards.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    query = select(SimCard).where(SimCard.organization_id == org)
    query = query.where(SimCard.archived_at.is_not(None) if archived else SimCard.archived_at.is_(None))
    if status:
        query = query.where(SimCard.status == status)
    if free:  # qurilmaga biriktirilmagan
        query = query.where(SimCard.id.not_in(select(Device.sim_card_id).where(Device.sim_card_id.is_not(None))))
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(SimCard.phone.ilike(like), SimCard.iccid.ilike(like), SimCard.operator.ilike(like)))
    rows, total = await fleet.paginate(session, query.order_by(SimCard.phone), page, page_size)
    return Page(items=await _enrich(session, list(rows)), total=total, page=page, page_size=page_size)


@router.post("", response_model=SimOut, status_code=201)
async def create_sim(body: SimCreate, request: Request, user: User = Depends(require_permission("sim_cards.write")),
                     session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    s = SimCard(organization_id=org, **body.model_dump())
    session.add(s)
    await fleet.flush_unique(session, DUP)
    audit.record(session, action="sim.create", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="sim_card", entity_id=str(s.id), after=_snap(s))
    await session.commit()
    return (await _enrich(session, [s]))[0]


@router.get("/{sim_id}", response_model=SimOut)
async def get_sim(sim_id: uuid.UUID, user: User = Depends(require_permission("sim_cards.read")),
                  session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    return (await _enrich(session, [await _get(session, org, sim_id)]))[0]


@router.patch("/{sim_id}", response_model=SimOut)
async def update_sim(sim_id: uuid.UUID, body: SimUpdate, request: Request,
                     user: User = Depends(require_permission("sim_cards.write")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    s = await _get(session, org, sim_id)
    if s.archived_at:
        raise HTTPException(409, "Arxivdagi SIM-kartani tahrirlab bo'lmaydi. Avval tiklang")
    data = body.model_dump(exclude_unset=True)
    a, e = data.get("activated_on", s.activated_on), data.get("expires_on", s.expires_on)
    if a and e and e < a:
        raise HTTPException(422, "Amal qilish muddati aktivatsiya sanasidan oldin bo'lishi mumkin emas")
    before = _snap(s)
    for k, v in data.items():
        setattr(s, k, v)
    audit.record(session, action="sim.update", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="sim_card", entity_id=str(s.id), before=before, after=_snap(s))
    await fleet.commit_unique(session, DUP)
    return (await _enrich(session, [s]))[0]


@router.delete("/{sim_id}", status_code=204)
async def archive_sim(sim_id: uuid.UUID, request: Request, user: User = Depends(require_permission("sim_cards.write")),
                      session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    s = await _get(session, org, sim_id)
    if (await session.execute(select(Device.id).where(Device.sim_card_id == s.id))).first():
        raise HTTPException(409, "SIM-karta qurilmaga biriktirilgan. Avval qurilmadan ajrating")
    s.archived_at = datetime.now(timezone.utc)
    audit.record(session, action="sim.archive", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="sim_card", entity_id=str(s.id))
    await session.commit()


@router.post("/{sim_id}/restore", response_model=SimOut)
async def restore_sim(sim_id: uuid.UUID, request: Request, user: User = Depends(require_permission("sim_cards.write")),
                      session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    s = await _get(session, org, sim_id)
    s.archived_at = None
    audit.record(session, action="sim.restore", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="sim_card", entity_id=str(s.id))
    await session.commit()
    return (await _enrich(session, [s]))[0]
