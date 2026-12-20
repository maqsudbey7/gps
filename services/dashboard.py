import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models import Device, Vehicle
from services.device_status import classify

MOVING_MIN_SPEED_KMH = 3.0


async def summary(session: AsyncSession, org_id: uuid.UUID | None, now: datetime | None = None) -> dict:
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
        # Quyidagilar keyingi bosqichlarda (safarlar PHASE 9, hodisalar PHASE 10) hisoblanadi
        "distance_today_km": None,
        "trips_today": None,
        "speed_violations_today": None,
        "new_alerts": None,
    }
