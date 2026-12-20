import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from dependencies import client_ip, require_permission
from models import Device, Driver, MaintenanceRecord, User, Vehicle, VehicleDocument
from schemas.fleet import (DocumentIn, DocumentOut, MaintenanceIn, MaintenanceOut, Page, VehicleCreate,
                           VehicleOut, VehicleUpdate)
from services import audit, fleet

router = APIRouter(prefix="/vehicles", tags=["vehicles"])
DUP = "Bu davlat raqami allaqachon mavjud"


def _snap(v: Vehicle) -> dict:
    return {c: getattr(v, c) for c in ("plate_number", "name", "brand", "model", "year", "vehicle_type",
                                         "vin", "odometer_km", "fuel_type", "tank_capacity_l", "status", "note")}


async def _with_driver(session: AsyncSession, org: uuid.UUID, vehicles: list[Vehicle]) -> list[VehicleOut]:
    cur = {a.vehicle_id: a.driver_id for a in await fleet.current_assignments(session, org)}
    names = {}
    if cur:
        ds = (await session.execute(select(Driver).where(Driver.id.in_(set(cur.values()))))).scalars().all()
        names = {d.id: f"{d.last_name} {d.first_name}" for d in ds}
    out = []
    for v in vehicles:
        o = VehicleOut.model_validate(v)
        o.driver_id = cur.get(v.id)
        o.driver_name = names.get(o.driver_id) if o.driver_id else None
        out.append(o)
    return out


@router.get("", response_model=Page)
async def list_vehicles(q: str | None = None, status: str | None = None, archived: bool = False,
                        page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                        user: User = Depends(require_permission("vehicles.read")),
                        session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    query = select(Vehicle).where(Vehicle.organization_id == org)
    query = query.where(Vehicle.archived_at.is_not(None) if archived else Vehicle.archived_at.is_(None))
    if status:
        query = query.where(Vehicle.status == status)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(Vehicle.plate_number.ilike(like), Vehicle.name.ilike(like),
                                Vehicle.brand.ilike(like), Vehicle.model.ilike(like), Vehicle.vin.ilike(like)))
    rows, total = await fleet.paginate(session, query.order_by(Vehicle.plate_number), page, page_size)
    return Page(items=await _with_driver(session, org, list(rows)), total=total, page=page, page_size=page_size)


@router.post("", response_model=VehicleOut, status_code=201)
async def create_vehicle(body: VehicleCreate, request: Request, user: User = Depends(require_permission("vehicles.write")),
                         session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    v = Vehicle(organization_id=org, **body.model_dump())
    session.add(v)
    await fleet.flush_unique(session, DUP)
    audit.record(session, action="vehicle.create", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="vehicle", entity_id=str(v.id), after=_snap(v))
    await session.commit()
    return (await _with_driver(session, org, [v]))[0]


@router.get("/{vehicle_id}", response_model=VehicleOut)
async def get_vehicle(vehicle_id: uuid.UUID, user: User = Depends(require_permission("vehicles.read")),
                      session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    return (await _with_driver(session, org, [await fleet.get_vehicle(session, org, vehicle_id)]))[0]


@router.patch("/{vehicle_id}", response_model=VehicleOut)
async def update_vehicle(vehicle_id: uuid.UUID, body: VehicleUpdate, request: Request,
                         user: User = Depends(require_permission("vehicles.write")),
                         session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    v = await fleet.get_vehicle(session, org, vehicle_id)
    if v.archived_at:
        raise HTTPException(409, "Arxivdagi transportni tahrirlab bo'lmaydi. Avval tiklang")
    before = _snap(v)
    for k, val in body.model_dump(exclude_unset=True).items():
        setattr(v, k, val)
    audit.record(session, action="vehicle.update", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="vehicle", entity_id=str(v.id), before=before, after=_snap(v))
    await fleet.commit_unique(session, DUP)
    return (await _with_driver(session, org, [v]))[0]


@router.delete("/{vehicle_id}", status_code=204)
async def archive_vehicle(vehicle_id: uuid.UUID, request: Request, user: User = Depends(require_permission("vehicles.write")),
                          session: AsyncSession = Depends(get_session)):
    """Arxivlash (ma'lumot o'chirilmaydi, GPS tarixi saqlanadi)."""
    from datetime import datetime, timezone
    org = fleet.org_of(user)
    v = await fleet.get_vehicle(session, org, vehicle_id)
    if (await session.execute(select(Device.id).where(Device.vehicle_id == v.id, Device.archived_at.is_(None)))).first():
        raise HTTPException(409, "Transportga GPS qurilma biriktirilgan. Avval qurilmani ajrating")
    now = datetime.now(timezone.utc)
    v.archived_at = now
    for a in await fleet.current_assignments(session, org):
        if a.vehicle_id == v.id:
            a.valid_to = now
    audit.record(session, action="vehicle.archive", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="vehicle", entity_id=str(v.id))
    await session.commit()


@router.post("/{vehicle_id}/restore", response_model=VehicleOut)
async def restore_vehicle(vehicle_id: uuid.UUID, request: Request, user: User = Depends(require_permission("vehicles.write")),
                          session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    v = await fleet.get_vehicle(session, org, vehicle_id)
    v.archived_at = None
    audit.record(session, action="vehicle.restore", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="vehicle", entity_id=str(v.id))
    await session.commit()
    return (await _with_driver(session, org, [v]))[0]


# --- Hujjatlar ---
@router.get("/{vehicle_id}/documents", response_model=list[DocumentOut])
async def list_documents(vehicle_id: uuid.UUID, user: User = Depends(require_permission("vehicles.read")),
                         session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await fleet.get_vehicle(session, org, vehicle_id)
    q = select(VehicleDocument).where(VehicleDocument.vehicle_id == vehicle_id).order_by(VehicleDocument.expires_on)
    return (await session.execute(q)).scalars().all()


@router.post("/{vehicle_id}/documents", response_model=DocumentOut, status_code=201)
async def add_document(vehicle_id: uuid.UUID, body: DocumentIn, request: Request,
                       user: User = Depends(require_permission("vehicles.write")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await fleet.get_vehicle(session, org, vehicle_id)
    d = VehicleDocument(organization_id=org, vehicle_id=vehicle_id, **body.model_dump())
    session.add(d)
    await session.flush()
    audit.record(session, action="vehicle.document.add", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="vehicle", entity_id=str(vehicle_id), after=body.model_dump(mode="json"))
    await session.commit()
    return d


@router.delete("/{vehicle_id}/documents/{doc_id}", status_code=204)
async def delete_document(vehicle_id: uuid.UUID, doc_id: uuid.UUID, request: Request,
                          user: User = Depends(require_permission("vehicles.write")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d = await session.get(VehicleDocument, doc_id)
    if not d or d.organization_id != org or d.vehicle_id != vehicle_id:
        raise HTTPException(404, "Hujjat topilmadi")
    await session.delete(d)
    audit.record(session, action="vehicle.document.delete", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="vehicle", entity_id=str(vehicle_id), before={"doc_type": d.doc_type, "number": d.number})
    await session.commit()


# --- Ta'mirlash tarixi ---
@router.get("/{vehicle_id}/maintenance", response_model=list[MaintenanceOut])
async def list_maintenance(vehicle_id: uuid.UUID, user: User = Depends(require_permission("vehicles.read")),
                           session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await fleet.get_vehicle(session, org, vehicle_id)
    q = select(MaintenanceRecord).where(MaintenanceRecord.vehicle_id == vehicle_id).order_by(MaintenanceRecord.performed_on.desc())
    return (await session.execute(q)).scalars().all()


@router.post("/{vehicle_id}/maintenance", response_model=MaintenanceOut, status_code=201)
async def add_maintenance(vehicle_id: uuid.UUID, body: MaintenanceIn, request: Request,
                          user: User = Depends(require_permission("vehicles.write")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await fleet.get_vehicle(session, org, vehicle_id)
    m = MaintenanceRecord(organization_id=org, vehicle_id=vehicle_id, **body.model_dump())
    session.add(m)
    await session.flush()
    audit.record(session, action="vehicle.maintenance.add", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="vehicle", entity_id=str(vehicle_id), after=body.model_dump(mode="json"))
    await session.commit()
    return m
