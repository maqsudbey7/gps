import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_session
from dependencies import client_ip, require_permission
from models import Device, DeviceAssignment, RawPacket, SimCard, User, Vehicle
from schemas.devices import AttachIn, DeviceAssignmentOut, DeviceCreate, DeviceOut, DeviceUpdate
from schemas.fleet import Page
from services import audit, fleet
from services.device_status import classify

router = APIRouter(prefix="/devices", tags=["devices"])
IMEI_TAKEN = "Bu IMEI allaqachon ro'yxatdan o'tgan"


def _u(dt):
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _snap(d: Device) -> dict:
    return {"imei": d.imei, "model": d.model, "manufacturer": d.manufacturer, "protocol": d.protocol,
            "firmware": d.firmware, "status": d.status, "sim_card_id": str(d.sim_card_id) if d.sim_card_id else None,
            "vehicle_id": str(d.vehicle_id) if d.vehicle_id else None}


async def _enrich(session: AsyncSession, devices: list[Device]) -> list[DeviceOut]:
    vids = {d.vehicle_id for d in devices if d.vehicle_id}
    sids = {d.sim_card_id for d in devices if d.sim_card_id}
    plates = {v.id: v.plate_number for v in (await session.execute(select(Vehicle).where(Vehicle.id.in_(vids)))).scalars()} if vids else {}
    phones = {s.id: s.phone for s in (await session.execute(select(SimCard).where(SimCard.id.in_(sids)))).scalars()} if sids else {}
    out = []
    for d in devices:
        o = DeviceOut.model_validate(d)
        o.connection_status = classify(d.last_seen_at, None, settings.online_max_minutes, settings.stale_max_minutes)
        o.vehicle_plate = plates.get(d.vehicle_id)
        o.sim_phone = phones.get(d.sim_card_id)
        out.append(o)
    return out


async def _get(session: AsyncSession, org: uuid.UUID, did: uuid.UUID) -> Device:
    d = await session.get(Device, did)
    if not d or d.organization_id != org:
        raise HTTPException(404, "Qurilma topilmadi")
    return d


async def _check_sim(session: AsyncSession, org: uuid.UUID, sim_id: uuid.UUID | None, device_id: uuid.UUID | None) -> None:
    if sim_id is None:
        return
    sim = await session.get(SimCard, sim_id)
    if not sim or sim.organization_id != org:
        raise HTTPException(404, "SIM-karta topilmadi")
    if sim.archived_at:
        raise HTTPException(409, "Arxivdagi SIM-kartani biriktirib bo'lmaydi")
    used = (await session.execute(select(Device.id).where(Device.sim_card_id == sim_id, Device.id != (device_id or uuid.uuid4())))).first()
    if used:
        raise HTTPException(409, "Bu SIM-karta boshqa qurilmaga biriktirilgan")


@router.get("", response_model=Page)
async def list_devices(q: str | None = None, connection: str | None = Query(None, pattern="^(online|stale|offline)$"),
                       attached: bool | None = None, archived: bool = False,
                       page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                       user: User = Depends(require_permission("devices.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    query = select(Device).where(Device.organization_id == org)
    query = query.where(Device.archived_at.is_not(None) if archived else Device.archived_at.is_(None))
    if attached is not None:
        query = query.where(Device.vehicle_id.is_not(None) if attached else Device.vehicle_id.is_(None))
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(Device.imei.ilike(like), Device.model.ilike(like), Device.manufacturer.ilike(like)))
    now = datetime.now(timezone.utc)
    on, st = timedelta(minutes=settings.online_max_minutes), timedelta(minutes=settings.stale_max_minutes)
    if connection == "online":
        query = query.where(Device.last_seen_at >= now - on)
    elif connection == "stale":
        query = query.where(Device.last_seen_at < now - on, Device.last_seen_at >= now - st)
    elif connection == "offline":
        query = query.where(or_(Device.last_seen_at.is_(None), Device.last_seen_at < now - st))
    rows, total = await fleet.paginate(session, query.order_by(Device.imei), page, page_size)
    return Page(items=await _enrich(session, list(rows)), total=total, page=page, page_size=page_size)


@router.post("", response_model=DeviceOut, status_code=201)
async def create_device(body: DeviceCreate, request: Request, user: User = Depends(require_permission("devices.write")),
                        session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await _check_sim(session, org, body.sim_card_id, None)
    d = Device(organization_id=org, **body.model_dump())
    session.add(d)
    await fleet.flush_unique(session, IMEI_TAKEN)
    audit.record(session, action="device.create", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="device", entity_id=str(d.id), after=_snap(d))
    await session.commit()
    return (await _enrich(session, [d]))[0]


@router.get("/{device_id}", response_model=DeviceOut)
async def get_device(device_id: uuid.UUID, user: User = Depends(require_permission("devices.read")),
                     session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    return (await _enrich(session, [await _get(session, org, device_id)]))[0]


@router.patch("/{device_id}", response_model=DeviceOut)
async def update_device(device_id: uuid.UUID, body: DeviceUpdate, request: Request,
                        user: User = Depends(require_permission("devices.write")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d = await _get(session, org, device_id)
    if d.archived_at:
        raise HTTPException(409, "Arxivdagi qurilmani tahrirlab bo'lmaydi. Avval tiklang")
    data = body.model_dump(exclude_unset=True)
    if "sim_card_id" in data:
        await _check_sim(session, org, data["sim_card_id"], d.id)
    before = _snap(d)
    for k, v in data.items():
        setattr(d, k, v)
    audit.record(session, action="device.update", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="device", entity_id=str(d.id), before=before, after=_snap(d))
    await fleet.commit_unique(session, "Bu SIM-karta boshqa qurilmaga biriktirilgan")
    return (await _enrich(session, [d]))[0]


async def _close_assignment(session: AsyncSession, device_id: uuid.UUID, now: datetime) -> None:
    for a in (await session.execute(select(DeviceAssignment).where(
            DeviceAssignment.device_id == device_id, DeviceAssignment.valid_to.is_(None)))).scalars():
        a.valid_to = now


@router.post("/{device_id}/attach", response_model=DeviceOut)
async def attach(device_id: uuid.UUID, body: AttachIn, request: Request, user: User = Depends(require_permission("devices.write")),
                 session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d = await _get(session, org, device_id)
    v = await fleet.get_vehicle(session, org, body.vehicle_id)  # boshqa tashkilot -> 404
    if d.archived_at or v.archived_at:
        raise HTTPException(409, "Arxivdagi qurilma yoki transportni biriktirib bo'lmaydi")
    if d.vehicle_id == v.id:
        return (await _enrich(session, [d]))[0]
    if d.vehicle_id:
        raise HTTPException(409, "Qurilma boshqa transportga biriktirilgan. Avval ajrating")
    if (await session.execute(select(Device.id).where(Device.vehicle_id == v.id))).first():
        raise HTTPException(409, "Bu transportda allaqachon GPS qurilma bor")
    d.vehicle_id = v.id
    session.add(DeviceAssignment(organization_id=org, device_id=d.id, vehicle_id=v.id))
    audit.record(session, action="device.attach", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="device", entity_id=str(d.id), after={"vehicle_id": str(v.id)})
    await fleet.commit_unique(session, "Bu transportda allaqachon GPS qurilma bor")
    return (await _enrich(session, [d]))[0]


@router.post("/{device_id}/detach", response_model=DeviceOut)
async def detach(device_id: uuid.UUID, request: Request, user: User = Depends(require_permission("devices.write")),
                 session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d = await _get(session, org, device_id)
    before = str(d.vehicle_id) if d.vehicle_id else None
    d.vehicle_id = None
    await _close_assignment(session, d.id, datetime.now(timezone.utc))
    audit.record(session, action="device.detach", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="device", entity_id=str(d.id), before={"vehicle_id": before})
    await session.commit()
    return (await _enrich(session, [d]))[0]


@router.delete("/{device_id}", status_code=204)
async def archive_device(device_id: uuid.UUID, request: Request, user: User = Depends(require_permission("devices.write")),
                         session: AsyncSession = Depends(get_session)):
    """Arxivlash: transportdan ajratiladi, SIM bo'shatiladi. IMEI band qoladi (tarix saqlanadi)."""
    org = fleet.org_of(user)
    d = await _get(session, org, device_id)
    d.archived_at = datetime.now(timezone.utc)
    d.vehicle_id = None
    d.sim_card_id = None
    await _close_assignment(session, d.id, d.archived_at)
    audit.record(session, action="device.archive", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="device", entity_id=str(d.id))
    await session.commit()


@router.post("/{device_id}/restore", response_model=DeviceOut)
async def restore_device(device_id: uuid.UUID, request: Request, user: User = Depends(require_permission("devices.write")),
                         session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d = await _get(session, org, device_id)
    d.archived_at = None
    audit.record(session, action="device.restore", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="device", entity_id=str(d.id))
    await session.commit()
    return (await _enrich(session, [d]))[0]


@router.get("/{device_id}/history", response_model=list[DeviceAssignmentOut])
async def history(device_id: uuid.UUID, user: User = Depends(require_permission("devices.read")),
                  session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await _get(session, org, device_id)
    q = select(DeviceAssignment).where(DeviceAssignment.device_id == device_id).order_by(DeviceAssignment.valid_from.desc())
    return (await session.execute(q)).scalars().all()


@router.get("/{device_id}/diagnostics")
async def diagnostics(device_id: uuid.UUID, user: User = Depends(require_permission("devices.read")),
                      session: AsyncSession = Depends(get_session)):
    """Qurilma holati. Paket statistikasi GPS server (PHASE 7) yozgan raw_packets'dan olinadi; hozircha bo'sh bo'lishi mumkin."""
    org = fleet.org_of(user)
    d = await _get(session, org, device_id)
    now = datetime.now(timezone.utc)
    seen = d.last_seen_at.replace(tzinfo=timezone.utc) if d.last_seen_at and d.last_seen_at.tzinfo is None else d.last_seen_at
    since = now - timedelta(hours=24)
    counts = dict((await session.execute(
        select(RawPacket.result, func.count()).where(RawPacket.imei == d.imei, RawPacket.received_at >= since)
        .group_by(RawPacket.result))).all())
    recent = (await session.execute(select(RawPacket).where(RawPacket.imei == d.imei)
                                    .order_by(RawPacket.received_at.desc()).limit(10))).scalars().all()
    return {
        "connection_status": classify(d.last_seen_at, now, settings.online_max_minutes, settings.stale_max_minutes),
        "last_seen_at": _u(d.last_seen_at),
        "seconds_since_last_seen": int((now - seen).total_seconds()) if seen else None,
        "last_lat": d.last_lat, "last_lon": d.last_lon, "last_gps_time": _u(d.last_gps_time),
        "protocol": d.protocol,
        "protocol_verified": False,  # adapter haqiqiy qurilmada tekshirilmaguncha hech qachon True emas
        "packets_24h": counts,
        "recent_packets": [{"received_at": _u(p.received_at), "result": p.result, "remote_addr": p.remote_addr,
                            "payload_hex": p.payload_hex[:128]} for p in recent],
        "has_packet_data": bool(counts or recent),
    }
