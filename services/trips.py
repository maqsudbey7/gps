"""Safarlarni saqlash: kunlik (Asia/Tashkent) qayta qurish, qoidalarni o'qish/tekshirish."""
from __future__ import annotations

import logging
import uuid
from dataclasses import asdict, fields
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models import DriverAssignment, GpsPoint, Organization, Stop, Trip, TripBuild, Vehicle
from services.trip_detection import Pt, TripRules, detect

# O'zbekistonda yozgi vaqt yo'q: UTC+5 doimiy (tzdata bog'liqligisiz)
TASHKENT = timezone(timedelta(hours=5), "Asia/Tashkent")

# (min, max) chegaralar: noto'g'ri qoida algoritmni ishdan chiqarmasligi uchun
RULE_LIMITS: dict[str, tuple[float, float]] = {
    "moving_speed_kmh": (1, 30),
    "min_stop_seconds": (30, 7200),
    "min_trip_distance_m": (50, 5000),
    "min_trip_duration_s": (10, 3600),
    "max_gap_seconds": (60, 14400),
    "pause_min_seconds": (10, 1800),
}


def utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def day_bounds(d: date) -> tuple[datetime, datetime]:
    start = datetime(d.year, d.month, d.day, tzinfo=TASHKENT)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)


def local_day(dt: datetime) -> date:
    return utc(dt).astimezone(TASHKENT).date()


def today() -> date:
    return datetime.now(timezone.utc).astimezone(TASHKENT).date()


def days_between(d1: date, d2: date) -> list[date]:
    return [d1 + timedelta(days=i) for i in range((d2 - d1).days + 1)]


def rules_from(raw: dict | None) -> TripRules:
    base = TripRules()
    if not raw:
        return base
    kw = {}
    for f in fields(TripRules):
        if f.name in raw:
            kw[f.name] = type(getattr(base, f.name))(raw[f.name])
    return TripRules(**kw)


def validate_rules(raw: dict) -> TripRules:
    unknown = set(raw) - set(RULE_LIMITS)
    if unknown:
        raise ValueError(f"Noma'lum qoida: {', '.join(sorted(unknown))}")
    for k, v in raw.items():
        lo, hi = RULE_LIMITS[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not (lo <= v <= hi):
            raise ValueError(f"{k}: {lo} dan {hi} gacha son bo'lishi kerak")
    return rules_from(raw)


async def org_rules(session: AsyncSession, org_id: uuid.UUID) -> TripRules:
    org = await session.get(Organization, org_id)
    return rules_from((org.settings or {}).get("trip_rules") if org else None)


async def _needs_build(session: AsyncSession, vehicle_id: uuid.UUID, day: date, rules_hash: str) -> bool:
    b = (await session.execute(select(TripBuild).where(TripBuild.vehicle_id == vehicle_id, TripBuild.day == day))).scalar_one_or_none()
    if b is None or b.rules_hash != rules_hash:
        return True
    start, end = day_bounds(day)
    newest = (await session.execute(select(func.max(GpsPoint.received_at)).where(
        GpsPoint.vehicle_id == vehicle_id, GpsPoint.gps_time >= start, GpsPoint.gps_time < end))).scalar_one()
    if newest is not None and utc(newest) > utc(b.built_at):
        return True
    # "Davom etmoqda" safar vaqt o'tishi bilan (yangi nuqtasiz) tugagan bo'lishi mumkin: qayta baholaymiz
    stale_open = (await session.execute(select(Trip.id).where(
        Trip.vehicle_id == vehicle_id, Trip.day == day, Trip.in_progress.is_(True)).limit(1))).first()
    return stale_open is not None


async def load_points(session: AsyncSession, vehicle_id: uuid.UUID, start: datetime, end: datetime) -> list[GpsPoint]:
    rows = (await session.execute(select(GpsPoint).where(
        GpsPoint.vehicle_id == vehicle_id, GpsPoint.gps_time >= start, GpsPoint.gps_time < end)
        .order_by(GpsPoint.gps_time))).scalars().all()
    # Ingest "suspect_jump" deb belgilagan nuqtalar safar hisobiga kirmaydi (xaritada ko'rinadi)
    return [r for r in rows if not (r.sensors or {}).get("suspect_jump")]


async def build_day(session: AsyncSession, org_id: uuid.UUID, vehicle: Vehicle, day: date, rules: TripRules,
                    now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    start, end = day_bounds(day)
    rows = await load_points(session, vehicle.id, start, end)
    pts = [Pt(utc(r.gps_time), r.lat, r.lon, r.speed_kmh, r.ignition) for r in rows]
    trips, stops = detect(pts, rules, now=now, online_seconds=settings.online_max_minutes * 60)

    await session.execute(delete(Trip).where(Trip.vehicle_id == vehicle.id, Trip.day == day))
    await session.execute(delete(Stop).where(Stop.vehicle_id == vehicle.id, Stop.day == day))
    assigns = (await session.execute(select(DriverAssignment).where(
        DriverAssignment.vehicle_id == vehicle.id))).scalars().all()

    def driver_at(t: datetime) -> uuid.UUID | None:
        for a in assigns:
            if utc(a.valid_from) <= t and (a.valid_to is None or t < utc(a.valid_to)):
                return a.driver_id
        return None

    for t in trips:
        session.add(Trip(
            organization_id=org_id, vehicle_id=vehicle.id, driver_id=driver_at(t.started_at), day=day,
            started_at=t.started_at, ended_at=t.ended_at, start_lat=t.start_lat, start_lon=t.start_lon,
            end_lat=t.end_lat, end_lon=t.end_lon, distance_km=round(t.distance_m / 1000, 3), duration_s=t.duration_s,
            moving_s=t.moving_s, max_speed_kmh=t.max_speed_kmh,
            avg_speed_kmh=round(t.avg_speed_kmh, 1) if t.avg_speed_kmh is not None else None,
            stops_count=t.stops_count, in_progress=t.in_progress, incomplete=t.incomplete, point_count=t.point_count,
            computed_at=now))
    for s in stops:
        session.add(Stop(organization_id=org_id, vehicle_id=vehicle.id, day=day, arrived_at=s.arrived_at,
                         departed_at=s.departed_at, duration_s=s.duration_s, lat=s.lat, lon=s.lon, ignition_on=s.ignition_on))
    b = (await session.execute(select(TripBuild).where(TripBuild.vehicle_id == vehicle.id, TripBuild.day == day))).scalar_one_or_none()
    if b is None:
        session.add(TripBuild(organization_id=org_id, vehicle_id=vehicle.id, day=day, built_at=now, rules_hash=rules.hash()))
    else:
        b.built_at, b.rules_hash = now, rules.hash()
    await session.flush()


async def ensure_built(session: AsyncSession, org_id: uuid.UUID, vehicle: Vehicle, days: list[date],
                       rules: TripRules | None = None) -> int:
    """Eskirgan (yangi nuqta kelgan / qoida o'zgargan / hali hisoblanmagan) kunlarni qayta quradi. Soni qaytadi."""
    rules = rules or await org_rules(session, org_id)
    h = rules.hash()
    built = 0
    for d in days:
        if await _needs_build(session, vehicle.id, d, h):
            await build_day(session, org_id, vehicle, d, rules)
            built += 1
    if built:
        await session.commit()
    return built


async def build_recent(session_factory, now: datetime | None = None, active_minutes: int = 15, max_vehicles: int = 500) -> int:
    """Oxirgi `active_minutes` daqiqada ma'lumot yuborgan transportlar uchun BUGUNGI safarlarni qurib/yangilaydi (dashboard uchun fon ishi).
    Qurilgan vehicle soni qaytadi. Har tashkilot qoidalari alohida olinadi."""
    from models import Device
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(minutes=active_minutes)
    n = 0
    async with session_factory() as s:
        rows = (await s.execute(select(Vehicle).join(Device, Device.vehicle_id == Vehicle.id).where(
            Device.last_seen_at >= since, Vehicle.archived_at.is_(None), Device.archived_at.is_(None)).limit(max_vehicles))).scalars().all()
        for v in rows:
            try:
                await ensure_built(s, v.organization_id, v, [today()])
                n += 1
            except Exception:  # bitta transport xatosi qolganlarini to'xtatmasin
                logging.getLogger(__name__).exception("safar qurish xatosi vehicle=%s", v.id)
                await s.rollback()
    return n


def rules_dict(r: TripRules) -> dict:
    return asdict(r)
