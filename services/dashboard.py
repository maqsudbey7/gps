import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models import Device, Vehicle
from services.device_status import classify

MOVING_MIN_SPEED_KMH = 3.0


MAX_TRIP_VEHICLES = 200   # bundan katta parkda bugungi safarlar so'rov paytida qurilmaydi (None, soxta son emas)


async def _today_numbers(session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID | None) -> dict:
    from models import Event, Notification, Trip
    from services import trips as tsvc
    day = tsvc.today()
    start, end = tsvc.day_bounds(day)
    vehicles = (await session.execute(select(Vehicle).where(Vehicle.organization_id == org_id, Vehicle.archived_at.is_(None)))).scalars().all()
    out: dict = {"distance_today_km": None, "trips_today": None}
    if len(vehicles) <= MAX_TRIP_VEHICLES:
        for v in vehicles:
            await tsvc.ensure_built(session, org_id, v, [day])
        rows = (await session.execute(select(func.count(), func.coalesce(func.sum(Trip.distance_km), 0.0)).where(Trip.organization_id == org_id, Trip.day == day))).one()
        out = {"trips_today": rows[0], "distance_today_km": round(float(rows[1]), 1)}
    out["speed_violations_today"] = (await session.execute(select(func.count()).select_from(Event).where(
        Event.organization_id == org_id, Event.kind == "speed_limit", Event.at >= start, Event.at < end))).scalar_one()
    out["new_alerts"] = None if user_id is None else (await session.execute(select(func.count()).select_from(Notification).where(
        Notification.user_id == user_id, Notification.read_at.is_(None)))).scalar_one()
    return out


async def summary(session: AsyncSession, org_id: uuid.UUID | None, now: datetime | None = None, user_id: uuid.UUID | None = None) -> dict:
    """Barcha raqamlar bazadan hisoblanadi. Hali manbasi yo'q ko'rsatkichlar None (soxta son emas)."""
    now = now or datetime.now(timezone.utc)
    vq = select(func.count()).select_from(Vehicle).where(Vehicle.archived_at.is_(None))
    dq = select(Device).where(Device.archived_at.is_(None))
    if org_id:
        vq = vq.where(Vehicle.organization_id == org_id)
        dq = dq.where(Device.organization_id == org_id)
    total_vehicles = (await session.execute(vq)).scalar_one()
    devices = (await session.execute(dq)).scalars().all()

    counts = {"online": 0, "stale": 0, "offline": 0}
    moving = stopped = 0
    attached = 0
    for d in devices:
        st = classify(d.last_seen_at, now, settings.online_max_minutes, settings.stale_max_minutes)
        counts[st] += 1
        if d.vehicle_id:
            attached += 1
            if st == "online":
                if (d.last_speed_kmh or 0) > MOVING_MIN_SPEED_KMH:
                    moving += 1
                else:
                    stopped += 1
    today = await _today_numbers(session, org_id, user_id) if org_id else {}
    return {
        "vehicles_total": total_vehicles,
        "vehicles_moving": moving,
        "vehicles_stopped": stopped,
        # Qurilmasiz yoki qurilmasi offline/stale transportlar "online" emas
        "vehicles_offline": max(total_vehicles - moving - stopped, 0),
        "devices_total": len(devices),
        "devices_online": counts["online"],
        "devices_stale": counts["stale"],
        "devices_offline": counts["offline"],
        "devices_unattached": len(devices) - attached,
        # Super Admin (tashkilotsiz) uchun bu ko'rsatkichlar None
        "distance_today_km": today.get("distance_today_km"),
        "trips_today": today.get("trips_today"),
        "speed_violations_today": today.get("speed_violations_today"),
        "new_alerts": today.get("new_alerts"),
    }
