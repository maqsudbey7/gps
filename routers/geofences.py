import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from dependencies import client_ip, require_permission
from models import Geofence, GeofenceEvent, GeofenceState, GeofenceVehicle, User, Vehicle
from schemas.events import GeofenceCreate, GeofenceOut
from schemas.fleet import Page
from services import audit, fleet
from services import trips as tsvc
from datetime import datetime, timezone

router = APIRouter(prefix="/geofences", tags=["geofences"])


async def _get(session: AsyncSession, org: uuid.UUID, gid: uuid.UUID) -> Geofence:
    g = await session.get(Geofence, gid)
    if not g or g.organization_id != org:
        raise HTTPException(404, "Geozona topilmadi")
    return g


async def _out(session: AsyncSession, gs: list[Geofence]) -> list[GeofenceOut]:
    ids = [g.id for g in gs]
    links: dict[uuid.UUID, list[uuid.UUID]] = {}
    if ids:
        for gid, vid in (await session.execute(select(GeofenceVehicle.geofence_id, GeofenceVehicle.vehicle_id)
                                               .where(GeofenceVehicle.geofence_id.in_(ids)))).all():
            links.setdefault(gid, []).append(vid)
    out = []
    for g in gs:
        o = GeofenceOut.model_validate(g)
        o.vehicle_ids = links.get(g.id, [])
        out.append(o)
    return out


async def _check_vehicles(session: AsyncSession, org: uuid.UUID, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    ids = list(dict.fromkeys(ids))
    if not ids:
        return []
    found = set((await session.execute(select(Vehicle.id).where(Vehicle.id.in_(ids), Vehicle.organization_id == org))).scalars())
    if found != set(ids):
        raise HTTPException(404, "Transport topilmadi")  # boshqa tashkilot transporti ham shunday ko'rinadi
    return ids


def _snap(g: Geofence) -> dict:
    return {"name": g.name, "shape": g.shape, "center": [g.center_lat, g.center_lon], "radius_m": g.radius_m,
            "polygon_points": len(g.polygon or []), "all_vehicles": g.all_vehicles, "active": g.active,
            "hysteresis_m": g.hysteresis_m, "confirm_points": g.confirm_points}


@router.get("", response_model=Page)
async def list_geofences(q: str | None = None, archived: bool = False, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100),
                         user: User = Depends(require_permission("geofences.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    query = select(Geofence).where(Geofence.organization_id == org)
    query = query.where(Geofence.archived_at.is_not(None) if archived else Geofence.archived_at.is_(None))
    if q:
        query = query.where(Geofence.name.ilike(f"%{q.strip()}%"))
    rows, total = await fleet.paginate(session, query.order_by(Geofence.name), page, page_size)
    return Page(items=await _out(session, list(rows)), total=total, page=page, page_size=page_size)


@router.post("", response_model=GeofenceOut, status_code=201)
async def create_geofence(body: GeofenceCreate, request: Request, user: User = Depends(require_permission("geofences.write")),
                          session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    vids = await _check_vehicles(session, org, body.vehicle_ids)
    data = body.model_dump(exclude={"vehicle_ids", "schedule"})
    g = Geofence(organization_id=org, schedule=body.schedule.dump() if body.schedule else None, **data)
    session.add(g)
    await session.flush()
    for v in vids:
        session.add(GeofenceVehicle(geofence_id=g.id, vehicle_id=v, organization_id=org))
    audit.record(session, action="geofence.create", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="geofence", entity_id=str(g.id), after=_snap(g))
    await session.commit()
    return (await _out(session, [g]))[0]


@router.get("/{geofence_id}", response_model=GeofenceOut)
async def get_geofence(geofence_id: uuid.UUID, user: User = Depends(require_permission("geofences.read")),
                       session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    return (await _out(session, [await _get(session, org, geofence_id)]))[0]


@router.put("/{geofence_id}", response_model=GeofenceOut)
async def replace_geofence(geofence_id: uuid.UUID, body: GeofenceCreate, request: Request,
                           user: User = Depends(require_permission("geofences.write")), session: AsyncSession = Depends(get_session)):
    """To'liq almashtirish (muharrir shaklini to'liq yuboradi). Shakl/hudud o'zgarsa, joriy holatlar nolga tushadi."""
    org = fleet.org_of(user)
    g = await _get(session, org, geofence_id)
    if g.archived_at:
        raise HTTPException(409, "Arxivdagi geozonani tahrirlab bo'lmaydi. Avval tiklang")
    vids = await _check_vehicles(session, org, body.vehicle_ids)
    before = _snap(g)
    geometry_changed = (g.shape, g.center_lat, g.center_lon, g.radius_m, g.polygon) != (body.shape, body.center_lat, body.center_lon, body.radius_m, body.polygon)
    for k, v in body.model_dump(exclude={"vehicle_ids", "schedule"}).items():
        setattr(g, k, v)
    g.schedule = body.schedule.dump() if body.schedule else None
    old = set((await session.execute(select(GeofenceVehicle.vehicle_id).where(GeofenceVehicle.geofence_id == g.id))).scalars())
    new = set(vids)
    for v in old - new:
        await session.execute(delete(GeofenceVehicle).where(GeofenceVehicle.geofence_id == g.id, GeofenceVehicle.vehicle_id == v))
        await session.execute(delete(GeofenceState).where(GeofenceState.geofence_id == g.id, GeofenceState.vehicle_id == v))
    for v in new - old:
        session.add(GeofenceVehicle(geofence_id=g.id, vehicle_id=v, organization_id=org))
    if geometry_changed:
        await session.execute(delete(GeofenceState).where(GeofenceState.geofence_id == g.id))
    audit.record(session, action="geofence.update", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="geofence", entity_id=str(g.id), before=before, after=_snap(g))
    await session.commit()
    return (await _out(session, [g]))[0]


@router.delete("/{geofence_id}", status_code=204)
async def archive_geofence(geofence_id: uuid.UUID, request: Request, user: User = Depends(require_permission("geofences.write")),
                           session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    g = await _get(session, org, geofence_id)
    g.archived_at = datetime.now(timezone.utc)
    await session.execute(delete(GeofenceState).where(GeofenceState.geofence_id == g.id))
    audit.record(session, action="geofence.archive", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="geofence", entity_id=str(g.id))
    await session.commit()


@router.post("/{geofence_id}/restore", response_model=GeofenceOut)
async def restore_geofence(geofence_id: uuid.UUID, request: Request, user: User = Depends(require_permission("geofences.write")),
                           session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    g = await _get(session, org, geofence_id)
    g.archived_at = None
    audit.record(session, action="geofence.restore", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="geofence", entity_id=str(g.id))
    await session.commit()
    return (await _out(session, [g]))[0]


@router.get("/{geofence_id}/events")
async def geofence_events(geofence_id: uuid.UUID, date_from: date | None = None, date_to: date | None = None,
                          vehicle_id: uuid.UUID | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                          user: User = Depends(require_permission("geofences.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    g = await _get(session, org, geofence_id)
    q = select(GeofenceEvent).where(GeofenceEvent.geofence_id == g.id)
    if date_from:
        q = q.where(GeofenceEvent.at >= tsvc.day_bounds(date_from)[0])
    if date_to:
        q = q.where(GeofenceEvent.at < tsvc.day_bounds(date_to)[1])
    if vehicle_id:
        q = q.where(GeofenceEvent.vehicle_id == vehicle_id)
    rows, total = await fleet.paginate(session, q.order_by(GeofenceEvent.at.desc()), page, page_size)
    plates = {v.id: v.plate_number for v in (await session.execute(select(Vehicle).where(Vehicle.id.in_({r.vehicle_id for r in rows})))).scalars()} if rows else {}
    exits = [r for r in (await session.execute(q.where(GeofenceEvent.kind == "exit"))).scalars() if r.duration_s is not None]
    return {
        "total": total, "page": page, "page_size": page_size,
        "stats": {"visits": sum(1 for _ in exits), "total_inside_s": sum(r.duration_s for r in exits)},
        "items": [{"id": str(r.id), "vehicle_id": str(r.vehicle_id), "vehicle_plate": plates.get(r.vehicle_id), "kind": r.kind,
                   "at": tsvc.utc(r.at).isoformat(), "lat": r.lat, "lon": r.lon, "duration_s": r.duration_s, "in_schedule": r.in_schedule}
                  for r in rows],
    }
