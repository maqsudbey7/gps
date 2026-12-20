"""Analitika: grafiklar va jadvallar uchun JSON. Formulalar: docs/FORMULAS.md ("Hisobotlar va analitika")."""
import uuid
from collections import defaultdict
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_session
from dependencies import require_permission
from models import Device, Geofence, GeofenceEvent, User, Vehicle
from services import fleet, report_data as rd
from services import trips as tsvc
from services.device_status import classify

router = APIRouter(prefix="/analytics", tags=["analytics"])
MAX_ANALYTICS_DAYS = 31


@router.get("/overview")
async def overview(date_from: date | None = None, date_to: date | None = None, vehicle_id: uuid.UUID | None = None,
                   user: User = Depends(require_permission("analytics.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d2 = date_to or tsvc.today()
    d1 = date_from or d2
    if vehicle_id:
        await fleet.get_vehicle(session, org, vehicle_id)   # boshqa tashkilot transporti -> 404
    if d1 > d2:
        raise HTTPException(422, "Boshlanish sanasi tugash sanasidan keyin bo'lishi mumkin emas")
    if (d2 - d1).days + 1 > MAX_ANALYTICS_DAYS:
        raise HTTPException(422, f"Analitika uchun sana oralig'i {MAX_ANALYTICS_DAYS} kundan oshmasligi kerak (uzoq davr uchun hisobot yarating)")
    c = await rd.collect(session, org, d1, d2, vehicle_id)

    days = []
    for d in c.days:
        s = rd.day_stats(c, d)
        days.append({"date": d.isoformat(), **{k: s[k] for k in ("distance_km", "trips", "vehicles", "moving_s", "stopped_s", "stops", "max_speed", "avg_speed")}})
    vehicles = []
    for vid, v in c.vehicles.items():
        s = rd.vehicle_stats(c, vid)
        vehicles.append({"vehicle_id": str(vid), "plate_number": v.plate_number, "name": v.name, **s, "active_days_pct": s["active_days"] / len(c.days) * 100})
    vehicles.sort(key=lambda x: -x["distance_km"])
    drivers = [{**s, "driver_id": str(s["driver_id"]) if s["driver_id"] else None} for s in rd.driver_stats(c)]

    now = datetime.now(timezone.utc)
    devs = (await session.execute(select(Device).where(Device.organization_id == org, Device.archived_at.is_(None)))).scalars().all()
    plates = {v.id: v.plate_number for v in (await session.execute(select(Vehicle).where(Vehicle.organization_id == org))).scalars()}
    attention = []
    for dv in devs:
        st = classify(dv.last_seen_at, now, settings.online_max_minutes, settings.stale_max_minutes)
        if st != "online":
            attention.append({"imei": dv.imei, "plate_number": plates.get(dv.vehicle_id), "status": st,
                              "last_seen_at": tsvc.utc(dv.last_seen_at).isoformat() if dv.last_seen_at else None})
    attention.sort(key=lambda x: (x["status"] != "offline", x["imei"]))

    start, _ = tsvc.day_bounds(d1)
    _, end = tsvc.day_bounds(d2)
    gq = select(GeofenceEvent).where(GeofenceEvent.organization_id == org, GeofenceEvent.at >= start, GeofenceEvent.at < end,
                                     GeofenceEvent.vehicle_id.in_(list(c.vehicles) or [uuid.uuid4()]))
    gnames = {g.id: g.name for g in (await session.execute(select(Geofence).where(Geofence.organization_id == org))).scalars()}
    ga: dict = defaultdict(lambda: {"visits": 0, "inside_s": 0})
    for e in (await session.execute(gq)).scalars():
        if e.kind == "exit" and e.duration_s is not None:
            ga[e.geofence_id]["visits"] += 1
            ga[e.geofence_id]["inside_s"] += e.duration_s
    geofences = [{"geofence_id": str(g), "name": gnames.get(g, "?"), **a} for g, a in sorted(ga.items(), key=lambda x: -x[1]["visits"])]

    from routers.fuel import fleet_summary
    fuel_info = await fleet_summary(session, org, d1, d2, vehicle_id)
    if not fuel_info["available"] and not fuel_info["uncalibrated"]:
        fuel_info["note"] = "Yoqilg'i datchigi sozlanmagan (Yoqilg'i bo'limida manba va kalibrovka kiriting); kalibrovkasiz litr ko'rsatilmaydi"

    total_dist = sum(v["distance_km"] for v in vehicles)
    total_moving = sum(v["moving_s"] for v in vehicles)
    total_work = sum(v["work_s"] for v in vehicles)
    speeds = [v["max_speed"] for v in vehicles if v["max_speed"] is not None]
    return {
        "date_from": d1.isoformat(), "date_to": d2.isoformat(),
        "totals": {"distance_km": total_dist, "trips": sum(v["trips"] for v in vehicles), "moving_s": total_moving, "work_s": total_work,
                   "idle_s": sum(v["idle_s"] for v in vehicles), "stopped_s": sum(v["stopped_s"] for v in vehicles),
                   "stops": sum(v["stops"] for v in vehicles), "speeding": sum(v["speeding"] for v in vehicles),
                   "max_speed": max(speeds) if speeds else None, "avg_speed": (total_dist / (total_moving / 3600)) if total_moving else None,
                   "moving_pct": (total_moving / total_work * 100) if total_work else None,
                   "active_vehicles": sum(1 for v in vehicles if v["trips"]), "vehicles": len(vehicles)},
        "days": days, "vehicles": vehicles, "drivers": drivers, "devices_attention": attention, "geofences": geofences,
        "fuel": fuel_info,
        "speeding_note": rd.SPEED_NOTE,
    }
