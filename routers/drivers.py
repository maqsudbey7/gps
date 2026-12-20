import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from dependencies import client_ip, require_permission
from models import Driver, DriverAssignment, User, Vehicle
from schemas.fleet import AssignIn, AssignmentOut, DriverCreate, DriverOut, DriverUpdate, Page
from services import audit, fleet

router = APIRouter(prefix="/drivers", tags=["drivers"])


def _snap(d: Driver) -> dict:
    snap = {c: str(getattr(d, c)) if getattr(d, c) is not None else None
            for c in ("first_name", "last_name", "phone", "license_number", "license_expires_on", "status", "note")}
    snap["shift"] = d.shift
    return snap


async def _with_vehicle(session: AsyncSession, org: uuid.UUID, drivers: list[Driver]) -> list[DriverOut]:
    cur = {a.driver_id: a.vehicle_id for a in await fleet.current_assignments(session, org)}
    plates = {}
    if cur:
        vs = (await session.execute(select(Vehicle).where(Vehicle.id.in_(set(cur.values()))))).scalars().all()
        plates = {v.id: v.plate_number for v in vs}
    out = []
    for d in drivers:
        o = DriverOut.model_validate(d)
        o.vehicle_id = cur.get(d.id)
        o.vehicle_plate = plates.get(o.vehicle_id) if o.vehicle_id else None
        out.append(o)
    return out


@router.get("", response_model=Page)
async def list_drivers(q: str | None = None, status: str | None = None, archived: bool = False,
                       page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                       user: User = Depends(require_permission("drivers.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    query = select(Driver).where(Driver.organization_id == org)
    query = query.where(Driver.archived_at.is_not(None) if archived else Driver.archived_at.is_(None))
    if status:
        query = query.where(Driver.status == status)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(Driver.first_name.ilike(like), Driver.last_name.ilike(like),
                                Driver.phone.ilike(like), Driver.license_number.ilike(like)))
    rows, total = await fleet.paginate(session, query.order_by(Driver.last_name, Driver.first_name), page, page_size)
    return Page(items=await _with_vehicle(session, org, list(rows)), total=total, page=page, page_size=page_size)


@router.post("", response_model=DriverOut, status_code=201)
async def create_driver(body: DriverCreate, request: Request, user: User = Depends(require_permission("drivers.write")),
                        session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d = Driver(organization_id=org, shift=body.shift.dump() if body.shift else None, **body.model_dump(exclude={"shift"}))
    session.add(d)
    await session.flush()
    audit.record(session, action="driver.create", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="driver", entity_id=str(d.id), after=_snap(d))
    await session.commit()
    return (await _with_vehicle(session, org, [d]))[0]


@router.get("/{driver_id}", response_model=DriverOut)
async def get_driver(driver_id: uuid.UUID, user: User = Depends(require_permission("drivers.read")),
                     session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    return (await _with_vehicle(session, org, [await fleet.get_driver(session, org, driver_id)]))[0]


@router.patch("/{driver_id}", response_model=DriverOut)
async def update_driver(driver_id: uuid.UUID, body: DriverUpdate, request: Request,
                        user: User = Depends(require_permission("drivers.write")), session: AsyncSession = Depends(get_session)):
    from fastapi import HTTPException
    org = fleet.org_of(user)
    d = await fleet.get_driver(session, org, driver_id)
    if d.archived_at:
        raise HTTPException(409, "Arxivdagi haydovchini tahrirlab bo'lmaydi. Avval tiklang")
    before = _snap(d)
    for k, v in body.model_dump(exclude_unset=True, exclude={"shift"}).items():
        setattr(d, k, v)
    if "shift" in body.model_fields_set:
        d.shift = body.shift.dump() if body.shift else None
    audit.record(session, action="driver.update", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="driver", entity_id=str(d.id), before=before, after=_snap(d))
    await session.commit()
    return (await _with_vehicle(session, org, [d]))[0]


@router.delete("/{driver_id}", status_code=204)
async def archive_driver(driver_id: uuid.UUID, request: Request, user: User = Depends(require_permission("drivers.write")),
                         session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d = await fleet.get_driver(session, org, driver_id)
    now = datetime.now(timezone.utc)
    d.archived_at = now
    for a in await fleet.current_assignments(session, org):
        if a.driver_id == d.id:
            a.valid_to = now
    audit.record(session, action="driver.archive", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="driver", entity_id=str(d.id))
    await session.commit()


@router.post("/{driver_id}/restore", response_model=DriverOut)
async def restore_driver(driver_id: uuid.UUID, request: Request, user: User = Depends(require_permission("drivers.write")),
                         session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d = await fleet.get_driver(session, org, driver_id)
    d.archived_at = None
    audit.record(session, action="driver.restore", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="driver", entity_id=str(d.id))
    await session.commit()
    return (await _with_vehicle(session, org, [d]))[0]


@router.post("/{driver_id}/assign", response_model=DriverOut)
async def assign_driver(driver_id: uuid.UUID, body: AssignIn, request: Request,
                        user: User = Depends(require_permission("drivers.write")), session: AsyncSession = Depends(get_session)):
    from fastapi import HTTPException
    org = fleet.org_of(user)
    d = await fleet.get_driver(session, org, driver_id)
    v = await fleet.get_vehicle(session, org, body.vehicle_id)  # boshqa tashkilot transporti -> 404
    if d.archived_at or v.archived_at:
        raise HTTPException(409, "Arxivdagi haydovchi yoki transportni biriktirib bo'lmaydi")
    await fleet.assign(session, org, d, v)
    audit.record(session, action="driver.assign", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="driver", entity_id=str(d.id), after={"vehicle_id": str(v.id)})
    await session.commit()
    return (await _with_vehicle(session, org, [d]))[0]


@router.post("/{driver_id}/unassign", response_model=DriverOut)
async def unassign_driver(driver_id: uuid.UUID, request: Request, user: User = Depends(require_permission("drivers.write")),
                          session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d = await fleet.get_driver(session, org, driver_id)
    now = datetime.now(timezone.utc)
    for a in await fleet.current_assignments(session, org):
        if a.driver_id == d.id:
            a.valid_to = now
    audit.record(session, action="driver.unassign", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="driver", entity_id=str(d.id))
    await session.commit()
    return (await _with_vehicle(session, org, [d]))[0]


@router.get("/{driver_id}/assignments", response_model=list[AssignmentOut])
async def assignment_history(driver_id: uuid.UUID, user: User = Depends(require_permission("drivers.read")),
                             session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await fleet.get_driver(session, org, driver_id)
    q = select(DriverAssignment).where(DriverAssignment.driver_id == driver_id).order_by(DriverAssignment.valid_from.desc())
    return (await session.execute(q)).scalars().all()
