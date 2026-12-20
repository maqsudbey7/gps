"""Safarlar, marshrut tarixi, nuqtalar va eksport."""
import csv
import io
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from xml.sax.saxutils import escape

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from dependencies import client_ip, require_permission
from models import Driver, GpsPoint, Organization, Stop, Trip, User, Vehicle
from schemas.fleet import Page
from schemas.trips import StopOut, TripOut
from services import audit, fleet, trips as svc
from services.trip_detection import downsample

router = APIRouter(tags=["trips"])
MAX_TRIP_DAYS = 31
MAX_ROUTE_DAYS = 7
MAX_FLEET_DAYS = 3


def _range(d1: date | None, d2: date | None, max_days: int) -> list[date]:
    d2 = d2 or d1 or svc.today()
    d1 = d1 or d2
    if d1 > d2:
        raise HTTPException(422, "Boshlanish sanasi tugash sanasidan keyin bo'lishi mumkin emas")
    if (d2 - d1).days + 1 > max_days:
        raise HTTPException(422, f"Sana oralig'i {max_days} kundan oshmasligi kerak")
    return svc.days_between(d1, d2)


async def _enrich(session: AsyncSession, trips: list[Trip]) -> list[TripOut]:
    vids = {t.vehicle_id for t in trips}
    dids = {t.driver_id for t in trips if t.driver_id}
    plates = {v.id: v.plate_number for v in (await session.execute(select(Vehicle).where(Vehicle.id.in_(vids)))).scalars()} if vids else {}
    names = {d.id: f"{d.last_name} {d.first_name}" for d in (await session.execute(select(Driver).where(Driver.id.in_(dids)))).scalars()} if dids else {}
    out = []
    for t in trips:
        o = TripOut.model_validate(t)
        o.vehicle_plate, o.driver_name = plates.get(t.vehicle_id), names.get(t.driver_id)
        out.append(o)
    return out


# ---------------- qoidalar ----------------
@router.get("/trips/rules")
async def get_rules(user: User = Depends(require_permission("trips.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    return {"rules": svc.rules_dict(await svc.org_rules(session, org)), "limits": svc.RULE_LIMITS}


@router.put("/trips/rules")
async def put_rules(request: Request, body: dict = Body(...), user: User = Depends(require_permission("settings.write")),
                    session: AsyncSession = Depends(get_session)):
    org_id = fleet.org_of(user)
    try:
        new = svc.validate_rules(body)
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e))
    org = await session.get(Organization, org_id)
    before = svc.rules_dict(svc.rules_from((org.settings or {}).get("trip_rules")))
    st = dict(org.settings or {})
    st["trip_rules"] = {k: body[k] for k in body}  # faqat berilganlar; qolganlari standart
    org.settings = st
    audit.record(session, action="trip_rules.update", actor_id=user.id, org_id=org_id, ip=client_ip(request),
                 entity="organization", entity_id=str(org_id), before=before, after=svc.rules_dict(new))
    await session.commit()
    return {"rules": svc.rules_dict(new), "limits": svc.RULE_LIMITS}


# ---------------- safarlar ----------------
@router.get("/trips", response_model=Page)
async def list_trips(vehicle_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
                     page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                     user: User = Depends(require_permission("trips.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    days = _range(date_from, date_to, MAX_TRIP_DAYS if vehicle_id else MAX_FLEET_DAYS)
    rules = await svc.org_rules(session, org)
    if vehicle_id:
        vehicles = [await fleet.get_vehicle(session, org, vehicle_id)]
    else:
        start, _ = svc.day_bounds(days[0])
        _, end = svc.day_bounds(days[-1])
        vids = (await session.execute(select(GpsPoint.vehicle_id).where(
            GpsPoint.organization_id == org, GpsPoint.vehicle_id.is_not(None),
            GpsPoint.gps_time >= start, GpsPoint.gps_time < end).distinct())).scalars().all()
        vehicles = list((await session.execute(select(Vehicle).where(Vehicle.id.in_(vids), Vehicle.organization_id == org))).scalars()) if vids else []
    for v in vehicles:
        await svc.ensure_built(session, org, v, days, rules)
    q = select(Trip).where(Trip.organization_id == org, Trip.day >= days[0], Trip.day <= days[-1])
    if vehicle_id:
        q = q.where(Trip.vehicle_id == vehicle_id)
    rows, total = await fleet.paginate(session, q.order_by(Trip.started_at.desc()), page, page_size)
    return Page(items=await _enrich(session, list(rows)), total=total, page=page, page_size=page_size)


@router.get("/trips/{trip_id}", response_model=TripOut)
async def get_trip(trip_id: uuid.UUID, user: User = Depends(require_permission("trips.read")),
                   session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    t = await session.get(Trip, trip_id)
    if not t or t.organization_id != org:
        raise HTTPException(404, "Safar topilmadi")
    return (await _enrich(session, [t]))[0]


# ---------------- marshrut ----------------
def _iso(dt: datetime) -> str:
    return svc.utc(dt).isoformat()


@router.get("/vehicles/{vehicle_id}/route")
async def route(vehicle_id: uuid.UUID, date_from: date | None = None, date_to: date | None = None,
                max_points: int = Query(3000, ge=50, le=10000),
                user: User = Depends(require_permission("trips.read")), session: AsyncSession = Depends(get_session)):
    """Marshrut: soddalashtirilgan chiziq (RDP), safarlar, to'xtashlar va jamlanma. To'liq nuqtalar: /points."""
    org = fleet.org_of(user)
    v = await fleet.get_vehicle(session, org, vehicle_id)
    days = _range(date_from, date_to, MAX_ROUTE_DAYS)
    await svc.ensure_built(session, org, v, days)
    start, _ = svc.day_bounds(days[0])
    _, end = svc.day_bounds(days[-1])
    rows = await svc.load_points(session, vehicle_id, start, end)
    coords = [(r.lat, r.lon) for r in rows]
    idx = downsample(coords, max_points) if coords else []
    points = [[rows[i].lat, rows[i].lon, _iso(rows[i].gps_time), rows[i].speed_kmh] for i in idx]
    trips = (await session.execute(select(Trip).where(Trip.vehicle_id == vehicle_id, Trip.day >= days[0], Trip.day <= days[-1])
                                   .order_by(Trip.started_at))).scalars().all()
    stops = (await session.execute(select(Stop).where(Stop.vehicle_id == vehicle_id, Stop.day >= days[0], Stop.day <= days[-1])
                                   .order_by(Stop.arrived_at))).scalars().all()
    speeds = [r.speed_kmh for r in rows if r.speed_kmh is not None]
    moving_s = sum(t.moving_s for t in trips)
    dist = sum(t.distance_km for t in trips)
    return {
        "vehicle_id": str(vehicle_id), "plate_number": v.plate_number, "date_from": days[0], "date_to": days[-1],
        "total_points": len(rows), "points": points, "simplified": len(idx) < len(rows),
        "trips": [t.model_dump(mode="json") for t in await _enrich(session, list(trips))],
        "stops": [StopOut.model_validate(s).model_dump(mode="json") for s in stops],
        "summary": {
            "distance_km": round(dist, 3), "trips_count": len(trips), "moving_s": moving_s,
            "stopped_s": sum(s.duration_s for s in stops), "stops_count": len(stops),
            "max_speed_kmh": max(speeds) if speeds else None,
            "avg_speed_kmh": round(dist / (moving_s / 3600), 1) if moving_s else None,
        },
    }


def _bound(d: datetime | None, default: datetime) -> datetime:
    return svc.utc(d) if d else default


@router.get("/vehicles/{vehicle_id}/points")
async def points(vehicle_id: uuid.UUID, date_from: date | None = None, date_to: date | None = None,
                 after: datetime | None = Query(None, description="kursor: oldingi sahifaning oxirgi gps_time"),
                 limit: int = Query(1000, ge=1, le=5000),
                 user: User = Depends(require_permission("trips.read")), session: AsyncSession = Depends(get_session)):
    """To'liq aniqlikdagi nuqtalar, kursor (keyset) bo'yicha sahifalanadi."""
    org = fleet.org_of(user)
    await fleet.get_vehicle(session, org, vehicle_id)
    days = _range(date_from, date_to, MAX_ROUTE_DAYS)
    start, _ = svc.day_bounds(days[0])
    _, end = svc.day_bounds(days[-1])
    q = select(GpsPoint).where(GpsPoint.vehicle_id == vehicle_id, GpsPoint.gps_time >= start, GpsPoint.gps_time < end)
    if after:
        q = q.where(GpsPoint.gps_time > svc.utc(after))
    rows = (await session.execute(q.order_by(GpsPoint.gps_time).limit(limit + 1))).scalars().all()
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": [{"lat": r.lat, "lon": r.lon, "time": _iso(r.gps_time), "speed_kmh": r.speed_kmh, "heading": r.heading,
                       "ignition": r.ignition, "satellites": r.satellites, "suspect_jump": bool((r.sensors or {}).get("suspect_jump"))}
                      for r in rows],
            "next_after": _iso(rows[-1].gps_time) if more and rows else None}


# ---------------- eksport ----------------
def _safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", s)[:40] or "vehicle"


async def _iter_points(session: AsyncSession, vehicle_id: uuid.UUID, start: datetime, end: datetime, chunk: int = 5000):
    after = None
    while True:
        q = select(GpsPoint).where(GpsPoint.vehicle_id == vehicle_id, GpsPoint.gps_time >= start, GpsPoint.gps_time < end)
        if after:
            q = q.where(GpsPoint.gps_time > after)
        rows = (await session.execute(q.order_by(GpsPoint.gps_time).limit(chunk))).scalars().all()
        if not rows:
            return
        for r in rows:
            yield r
        after = svc.utc(rows[-1].gps_time)
        if len(rows) < chunk:
            return


@router.get("/vehicles/{vehicle_id}/route/export")
async def export_route(vehicle_id: uuid.UUID, request: Request, fmt: str = Query("csv", alias="format", pattern="^(csv|gpx)$"),
                       date_from: date | None = None, date_to: date | None = None,
                       user: User = Depends(require_permission("trips.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    v = await fleet.get_vehicle(session, org, vehicle_id)
    days = _range(date_from, date_to, MAX_ROUTE_DAYS)
    start, _ = svc.day_bounds(days[0])
    _, end = svc.day_bounds(days[-1])
    audit.record(session, action="route.export", actor_id=user.id, org_id=org, ip=client_ip(request), entity="vehicle",
                 entity_id=str(vehicle_id), after={"format": fmt, "from": str(days[0]), "to": str(days[-1])})
    await session.commit()
    name = f"route_{_safe_name(v.plate_number)}_{days[0]}_{days[-1]}.{fmt}"

    async def gen():
        if fmt == "csv":
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["vaqt_asia_tashkent", "vaqt_utc", "lat", "lon", "tezlik_km_soat", "yo'nalish", "kalit", "yo'ldoshlar", "shubhali_sakrash"])
            yield "\ufeff" + buf.getvalue()  # Excel'da UTF-8 to'g'ri ochilishi uchun BOM
            async for r in _iter_points(session, vehicle_id, start, end):
                buf = io.StringIO()
                t = svc.utc(r.gps_time)
                csv.writer(buf).writerow([t.astimezone(svc.TASHKENT).strftime("%d.%m.%Y %H:%M:%S"), t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                          f"{r.lat:.6f}", f"{r.lon:.6f}", "" if r.speed_kmh is None else r.speed_kmh,
                                          "" if r.heading is None else r.heading, "" if r.ignition is None else int(r.ignition),
                                          "" if r.satellites is None else r.satellites, int(bool((r.sensors or {}).get("suspect_jump")))])
                yield buf.getvalue()
        else:
            yield ('<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="NAVOI GPS EXPORT" xmlns="http://www.topografix.com/GPX/1/1">\n'
                   f'<trk><name>{escape(v.plate_number)}</name><trkseg>\n')
            async for r in _iter_points(session, vehicle_id, start, end):
                t = svc.utc(r.gps_time).strftime("%Y-%m-%dT%H:%M:%SZ")
                yield f'<trkpt lat="{r.lat:.6f}" lon="{r.lon:.6f}"><time>{t}</time></trkpt>\n'
            yield "</trkseg></trk></gpx>\n"

    media = "text/csv; charset=utf-8" if fmt == "csv" else "application/gpx+xml"
    return StreamingResponse(gen(), media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})
