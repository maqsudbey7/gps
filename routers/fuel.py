"""Yoqilg'i: datchik sozlamasi (manba + kalibrovka), daraja grafigi, quyish/kamayish, sarf."""
import re
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from dependencies import client_ip, require_permission
from models import FuelSensor, Trip, User, Vehicle
from services import audit, fleet, fuel
from services import trips as tsvc

router = APIRouter(prefix="/fuel", tags=["fuel"])
MAX_FUEL_DAYS = 31


class SensorIn(BaseModel):
    source: str
    tank_capacity_l: float | None = Field(None, gt=0, le=5000)
    calibration: list[list[float]] = Field(default_factory=list, max_length=fuel.MAX_CALIBRATION_POINTS + 1)
    smoothing: int = Field(5, ge=1, le=15)
    refuel_min_l: float = Field(8.0, ge=1, le=500)
    drain_min_l: float = Field(10.0, ge=1, le=500)
    norm_l_per_100km: float | None = Field(None, gt=0, le=500)
    overuse_pct: float = Field(30.0, ge=5, le=300)

    @field_validator("source")
    @classmethod
    def _src(cls, v: str) -> str:
        if not re.fullmatch(r"io_\d{1,5}", v):
            raise ValueError("Manba 'io_<raqam>' ko'rinishida bo'lishi kerak (masalan io_9)")
        return v


def _out(s: FuelSensor) -> dict:
    return {"vehicle_id": str(s.vehicle_id), "source": s.source, "tank_capacity_l": s.tank_capacity_l, "calibration": s.calibration or [],
            "calibrated": len(s.calibration or []) >= 2, "smoothing": s.smoothing, "refuel_min_l": s.refuel_min_l, "drain_min_l": s.drain_min_l,
            "norm_l_per_100km": s.norm_l_per_100km, "overuse_pct": s.overuse_pct}


async def _sensor(session: AsyncSession, vid: uuid.UUID) -> FuelSensor | None:
    return (await session.execute(select(FuelSensor).where(FuelSensor.vehicle_id == vid))).scalar_one_or_none()


def _range(d1: date | None, d2: date | None) -> tuple[date, date]:
    d2 = d2 or d1 or tsvc.today()
    d1 = d1 or d2
    if d1 > d2:
        raise HTTPException(422, "Boshlanish sanasi tugash sanasidan keyin bo'lishi mumkin emas")
    if (d2 - d1).days + 1 > MAX_FUEL_DAYS:
        raise HTTPException(422, f"Sana oralig'i {MAX_FUEL_DAYS} kundan oshmasligi kerak")
    return d1, d2


@router.get("/vehicles/{vehicle_id}/sensor")
async def get_sensor(vehicle_id: uuid.UUID, user: User = Depends(require_permission("fuel.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await fleet.get_vehicle(session, org, vehicle_id)
    s = await _sensor(session, vehicle_id)
    return {"configured": s is not None, "sensor": _out(s) if s else None, "detected_sources": await fuel.detect_sources(session, vehicle_id)}


@router.put("/vehicles/{vehicle_id}/sensor")
async def put_sensor(vehicle_id: uuid.UUID, body: SensorIn, request: Request, user: User = Depends(require_permission("fuel.write")),
                     session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await fleet.get_vehicle(session, org, vehicle_id)
    try:
        table = fuel.validate_calibration(body.calibration, body.tank_capacity_l)
    except ValueError as e:
        raise HTTPException(422, str(e))
    s = await _sensor(session, vehicle_id)
    before = _out(s) if s else None
    if s is None:
        s = FuelSensor(organization_id=org, vehicle_id=vehicle_id, source=body.source)
        session.add(s)
    s.source, s.tank_capacity_l, s.calibration = body.source, body.tank_capacity_l, [[r, l] for r, l in table]
    s.smoothing, s.refuel_min_l, s.drain_min_l = body.smoothing, body.refuel_min_l, body.drain_min_l
    s.norm_l_per_100km, s.overuse_pct = body.norm_l_per_100km, body.overuse_pct
    await session.flush()
    audit.record(session, action="fuel_sensor.update", actor_id=user.id, org_id=org, ip=client_ip(request), entity="vehicle", entity_id=str(vehicle_id),
                 before=before, after=_out(s))
    await session.commit()
    return _out(s)


@router.delete("/vehicles/{vehicle_id}/sensor", status_code=204)
async def delete_sensor(vehicle_id: uuid.UUID, request: Request, user: User = Depends(require_permission("fuel.write")),
                        session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await fleet.get_vehicle(session, org, vehicle_id)
    s = await _sensor(session, vehicle_id)
    if s:
        audit.record(session, action="fuel_sensor.delete", actor_id=user.id, org_id=org, ip=client_ip(request), entity="vehicle",
                     entity_id=str(vehicle_id), before=_out(s))
        await session.delete(s)
        await session.commit()


async def distance_km(session: AsyncSession, vid: uuid.UUID, d1: date, d2: date) -> float:
    await tsvc.ensure_built(session, (await session.get(Vehicle, vid)).organization_id, await session.get(Vehicle, vid), tsvc.days_between(d1, d2))
    trips = (await session.execute(select(Trip).where(Trip.vehicle_id == vid, Trip.day >= d1, Trip.day <= d2))).scalars().all()
    return sum(t.distance_km for t in trips)


def _ev(e: fuel.FuelEvent) -> dict:
    return {"kind": e.kind, "start": e.start.isoformat(), "end": e.end.isoformat(), "liters": round(e.liters, 1),
            "before": round(e.before, 1), "after": round(e.after, 1)}


@router.get("/vehicles/{vehicle_id}/levels")
async def levels(vehicle_id: uuid.UUID, date_from: date | None = None, date_to: date | None = None, max_points: int = Query(600, ge=50, le=3000),
                 user: User = Depends(require_permission("fuel.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    await fleet.get_vehicle(session, org, vehicle_id)
    d1, d2 = _range(date_from, date_to)
    s = await _sensor(session, vehicle_id)
    if s is None:
        return {"configured": False, "calibrated": False, "points": [], "events": [], "summary": None}
    start, _ = tsvc.day_bounds(d1)
    _, end = tsvc.day_bounds(d2)
    dist = await distance_km(session, vehicle_id, d1, d2)
    a = await fuel.vehicle_analysis(session, s, start, end, dist)
    pts = fuel.decimate(a["points"], max_points)
    return {"configured": True, "calibrated": a["calibrated"], "source": s.source, "total_points": len(a["points"]),
            "points": [{"t": p.t.isoformat(), "raw": p.raw, "liters": round(p.liters, 1) if p.liters is not None else None, "speed": p.speed} for p in pts],
            "events": [_ev(e) for e in a["events"]], "summary": a["summary"],
            "norm_l_per_100km": s.norm_l_per_100km, "overuse": fuel.overuse(a["summary"], s.norm_l_per_100km, s.overuse_pct, 5.0),
            "note": None if a["calibrated"] else "Kalibrovka jadvali kiritilmagan: faqat xom datchik qiymati ko'rsatiladi, litr hisoblanmaydi"}


@router.get("/summary")
async def summary(date_from: date | None = None, date_to: date | None = None, user: User = Depends(require_permission("fuel.read")),
                  session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    d1, d2 = _range(date_from, date_to)
    return await fleet_summary(session, org, d1, d2)


async def fleet_summary(session: AsyncSession, org: uuid.UUID, d1: date, d2: date, only_vehicle: uuid.UUID | None = None) -> dict:
    q = select(FuelSensor, Vehicle).join(Vehicle, Vehicle.id == FuelSensor.vehicle_id).where(FuelSensor.organization_id == org, Vehicle.archived_at.is_(None))
    if only_vehicle:
        q = q.where(Vehicle.id == only_vehicle)
    start, _ = tsvc.day_bounds(d1)
    _, end = tsvc.day_bounds(d2)
    rows, uncal, events = [], [], []
    for sensor, v in (await session.execute(q.order_by(Vehicle.plate_number))).all():
        if len(sensor.calibration or []) < 2:
            uncal.append(v.plate_number)
            continue
        a = await fuel.vehicle_analysis(session, sensor, start, end, await distance_km(session, v.id, d1, d2))
        rows.append({"vehicle_id": str(v.id), "plate_number": v.plate_number, **a["summary"]})
        events += [{"plate_number": v.plate_number, **_ev(e)} for e in a["events"]]
    events.sort(key=lambda e: e["start"])
    tot = {k: sum((r[k] or 0) for r in rows) for k in ("refueled_l", "drained_l", "consumed_l", "distance_km")}
    tot["l_per_100km"] = (tot["consumed_l"] / tot["distance_km"] * 100) if tot["distance_km"] >= 1 else None
    return {"available": bool(rows), "vehicles": rows, "events": events, "totals": tot, "uncalibrated": uncal,
            "note": "Yoqilg'i hisobi faqat kalibrovka jadvali kiritilgan transportlar uchun; aniqlik datchik va kalibrovka sifatiga bog'liq"}
