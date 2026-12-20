"""Hisobot ma'lumotlarini yig'ish (formulalar: docs/FORMULAS.md, "Hisobotlar va analitika" bo'limi).

Barcha raqamlar saqlangan safarlar/to'xtashlar/hodisalar jadvalidan olinadi (safarlar kerak bo'lsa kunlar avtomatik qayta quriladi).
Kun chegarasi: Asia/Tashkent. Soxta/taxminiy qiymat yo'q: ma'lumot bo'lmasa bo'sh yoki 0 + izoh.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models import (Device, Driver, DriverAssignment, Event, Geofence, GeofenceEvent, GpsPoint, RawPacket, Stop, Trip,
                    Vehicle)
from services import trips as tsvc
from services.device_status import classify
from services.geofence_engine import in_schedule

# ustun turlari: text | int | km | dur (soniya -> soat) | kmh | dt | date | pct
@dataclass
class Col:
    key: str
    label: str
    kind: str = "text"


@dataclass
class Table:
    title: str
    columns: list[Col]
    rows: list[list]
    totals: list | None = None


@dataclass
class ReportData:
    title: str
    subtitle: str
    tables: list[Table]
    notes: list[str] = field(default_factory=list)
    chart: dict | None = None          # {"title", "labels", "values", "unit"}

    @property
    def row_count(self) -> int:
        return sum(len(t.rows) for t in self.tables)


KINDS: dict[str, dict] = {
    "daily": {"label": "Kunlik hisobot", "implemented": True, "needs": ["anchor_date"]},
    "weekly": {"label": "Haftalik hisobot", "implemented": True, "needs": ["anchor_date"]},
    "monthly": {"label": "Oylik hisobot", "implemented": True, "needs": ["anchor_date"]},
    "vehicle": {"label": "Transport hisoboti", "implemented": True, "needs": ["period", "vehicle_id"]},
    "driver": {"label": "Haydovchi hisoboti", "implemented": True, "needs": ["period"], "optional": ["driver_id"]},
    "route": {"label": "Marshrut (safarlar) hisoboti", "implemented": True, "needs": ["period"], "optional": ["vehicle_id"]},
    "distance": {"label": "Masofa hisoboti", "implemented": True, "needs": ["period"], "optional": ["vehicle_id"]},
    "stops": {"label": "To'xtashlar hisoboti", "implemented": True, "needs": ["period"], "optional": ["vehicle_id"]},
    "speed": {"label": "Tezlik qoidabuzarliklari", "implemented": True, "needs": ["period"], "optional": ["vehicle_id"],
              "note": "Faqat «Tezlik chegarasidan oshish» qoidasi yoqilgan davr uchun hodisa mavjud"},
    "geofence": {"label": "Geozona hisoboti", "implemented": True, "needs": ["period"], "optional": ["vehicle_id"]},
    "devices": {"label": "GPS qurilmalar hisoboti", "implemented": True, "needs": []},
    "fuel": {"label": "Yoqilg'i hisoboti", "implemented": True, "needs": ["period"], "optional": ["vehicle_id"],
             "note": "Faqat datchigi sozlangan va kalibrovka jadvali kiritilgan transportlar uchun; kalibrovkasiz litr ko'rsatilmaydi"},
}
MAX_DAYS = 92


def period_for(kind: str, anchor: date) -> tuple[date, date]:
    if kind == "daily":
        return anchor, anchor
    if kind == "weekly":
        mon = anchor - timedelta(days=anchor.weekday())
        return mon, mon + timedelta(days=6)
    if kind == "monthly":
        first = anchor.replace(day=1)
        nxt = (first + timedelta(days=32)).replace(day=1)
        return first, nxt - timedelta(days=1)
    raise ValueError(kind)


def fmt_period(d1: date, d2: date) -> str:
    f = lambda d: d.strftime("%d.%m.%Y")  # noqa: E731
    return f(d1) if d1 == d2 else f"{f(d1)} – {f(d2)}"


# ---------------- yig'ish ----------------
@dataclass
class Collected:
    org_id: uuid.UUID
    d1: date
    d2: date
    days: list[date]
    vehicles: dict[uuid.UUID, Vehicle]
    trips: list[Trip]
    stops: list[Stop]
    speed_events: list[Event]
    drivers: dict[uuid.UUID, Driver]
    assignments: list[DriverAssignment]

    def driver_at(self, vehicle_id: uuid.UUID, t: datetime) -> uuid.UUID | None:
        t = tsvc.utc(t)
        for a in self.assignments:
            if a.vehicle_id == vehicle_id and tsvc.utc(a.valid_from) <= t and (a.valid_to is None or t < tsvc.utc(a.valid_to)):
                return a.driver_id
        return None

    def driver_name(self, did: uuid.UUID | None) -> str:
        d = self.drivers.get(did) if did else None
        return f"{d.last_name} {d.first_name}" if d else "—"


async def collect(session: AsyncSession, org: uuid.UUID, d1: date, d2: date, vehicle_id: uuid.UUID | None = None) -> Collected:
    if d1 > d2:
        raise ValueError("Boshlanish sanasi tugash sanasidan keyin bo'lishi mumkin emas")
    days = tsvc.days_between(d1, d2)
    if len(days) > MAX_DAYS:
        raise ValueError(f"Sana oralig'i {MAX_DAYS} kundan oshmasligi kerak")
    q = select(Vehicle).where(Vehicle.organization_id == org, Vehicle.archived_at.is_(None))
    if vehicle_id:
        q = q.where(Vehicle.id == vehicle_id)
    vehicles = {v.id: v for v in (await session.execute(q.order_by(Vehicle.plate_number))).scalars()}
    start, _ = tsvc.day_bounds(d1)
    _, end = tsvc.day_bounds(d2)
    with_points = set((await session.execute(select(GpsPoint.vehicle_id).where(
        GpsPoint.organization_id == org, GpsPoint.vehicle_id.in_(list(vehicles) or [uuid.uuid4()]),
        GpsPoint.gps_time >= start, GpsPoint.gps_time < end).distinct())).scalars())
    rules = await tsvc.org_rules(session, org)
    for vid in with_points:
        await tsvc.ensure_built(session, org, vehicles[vid], days, rules)
    ids = list(vehicles) or [uuid.uuid4()]
    trips = list((await session.execute(select(Trip).where(Trip.organization_id == org, Trip.vehicle_id.in_(ids),
                                                           Trip.day >= d1, Trip.day <= d2).order_by(Trip.started_at))).scalars())
    stops = list((await session.execute(select(Stop).where(Stop.organization_id == org, Stop.vehicle_id.in_(ids),
                                                           Stop.day >= d1, Stop.day <= d2).order_by(Stop.arrived_at))).scalars())
    ev = list((await session.execute(select(Event).where(Event.organization_id == org, Event.vehicle_id.in_(ids), Event.kind == "speed_limit",
                                                         Event.at >= start, Event.at < end).order_by(Event.at))).scalars())
    drivers = {d.id: d for d in (await session.execute(select(Driver).where(Driver.organization_id == org))).scalars()}
    assigns = list((await session.execute(select(DriverAssignment).where(DriverAssignment.organization_id == org))).scalars())
    return Collected(org, d1, d2, days, vehicles, trips, stops, ev, drivers, assigns)


def _span(trips: list[Trip]) -> int:
    """Kun ichidagi ish vaqti: birinchi safar boshlanishidan oxirgi safar tugashigacha (soniya)."""
    if not trips:
        return 0
    return int((max(tsvc.utc(t.ended_at) for t in trips) - min(tsvc.utc(t.started_at) for t in trips)).total_seconds())


def vehicle_stats(c: Collected, vid: uuid.UUID) -> dict:
    ts = [t for t in c.trips if t.vehicle_id == vid]
    st = [s for s in c.stops if s.vehicle_id == vid]
    by_day: dict[date, list[Trip]] = defaultdict(list)
    for t in ts:
        by_day[t.day].append(t)
    dist = sum(t.distance_km for t in ts)
    moving = sum(t.moving_s for t in ts)
    speeds = [t.max_speed_kmh for t in ts if t.max_speed_kmh is not None]
    work = sum(_span(v) for v in by_day.values())
    return {
        "distance_km": dist, "trips": len(ts), "moving_s": moving, "work_s": work, "idle_s": max(work - moving, 0),
        "stopped_s": sum(s.duration_s for s in st), "stops": len(st), "pauses": sum(t.stops_count for t in ts),
        "max_speed": max(speeds) if speeds else None, "avg_speed": (dist / (moving / 3600)) if moving else None,
        "active_days": len(by_day), "speeding": sum(1 for e in c.speed_events if e.vehicle_id == vid),
        "moving_pct": (moving / work * 100) if work else None,
    }


def day_stats(c: Collected, day: date, vid: uuid.UUID | None = None) -> dict:
    ts = [t for t in c.trips if t.day == day and (vid is None or t.vehicle_id == vid)]
    dist = sum(t.distance_km for t in ts)
    moving = sum(t.moving_s for t in ts)
    speeds = [t.max_speed_kmh for t in ts if t.max_speed_kmh is not None]
    return {"distance_km": dist, "trips": len(ts), "moving_s": moving, "vehicles": len({t.vehicle_id for t in ts}),
            "max_speed": max(speeds) if speeds else None, "avg_speed": (dist / (moving / 3600)) if moving else None,
            "stopped_s": sum(s.duration_s for s in c.stops if s.day == day and (vid is None or s.vehicle_id == vid)),
            "stops": sum(1 for s in c.stops if s.day == day and (vid is None or s.vehicle_id == vid))}


def driver_stats(c: Collected) -> list[dict]:
    groups: dict[uuid.UUID | None, list[Trip]] = defaultdict(list)
    for t in c.trips:
        groups[t.driver_id].append(t)
    sp: dict[uuid.UUID | None, int] = defaultdict(int)
    for e in c.speed_events:
        sp[c.driver_at(e.vehicle_id, e.at)] += 1
    out = []
    for did in sorted(set(groups) | set(sp), key=lambda d: (d is None, c.driver_name(d))):
        ts = groups.get(did, [])
        dist, moving = sum(t.distance_km for t in ts), sum(t.moving_s for t in ts)
        speeds = [t.max_speed_kmh for t in ts if t.max_speed_kmh is not None]
        shift = c.drivers[did].shift if did in c.drivers else None
        out_km = sum(t.distance_km for t in ts if shift and not in_schedule(shift, tsvc.utc(t.started_at).astimezone(tsvc.TASHKENT).replace(tzinfo=None)))
        out.append({"driver_id": did, "name": c.driver_name(did) if did else "Haydovchi biriktirilmagan", "distance_km": dist, "trips": len(ts),
                    "has_shift": bool(shift), "outside_shift_km": out_km if shift else None, "in_shift_km": (dist - out_km) if shift else None,
                    "moving_s": moving, "max_speed": max(speeds) if speeds else None, "avg_speed": (dist / (moving / 3600)) if moving else None,
                    "speeding": sp.get(did, 0), "vehicles": len({t.vehicle_id for t in ts}), "active_days": len({t.day for t in ts})})
    return out


# ---------------- hisobot turlari ----------------
def _sub(org_name: str, d1: date, d2: date, extra: str = "") -> str:
    return f"{org_name} · {fmt_period(d1, d2)}{(' · ' + extra) if extra else ''}"


SPEED_NOTE = "Tezlik qoidabuzarliklari faqat «Tezlik chegarasidan oshish» qoidasi yoqilgan vaqt uchun yoziladi (Bildirishnomalar → Qoidalar)."


async def build(session: AsyncSession, org_id: uuid.UUID, org_name: str, kind: str, params: dict) -> ReportData:
    p = params
    if kind in ("daily", "weekly", "monthly"):
        d1, d2 = period_for(kind, date.fromisoformat(p["anchor_date"]))
    elif kind == "devices":
        d1 = d2 = tsvc.today()
    else:
        d1, d2 = date.fromisoformat(p["date_from"]), date.fromisoformat(p["date_to"])
    vid = uuid.UUID(p["vehicle_id"]) if p.get("vehicle_id") else None
    if kind == "devices":
        return await _devices(session, org_id, org_name)
    c = await collect(session, org_id, d1, d2, vid)
    fn = {"daily": _summary, "weekly": _summary, "monthly": _summary, "vehicle": _vehicle, "driver": _driver, "route": _route,
          "distance": _distance, "stops": _stops, "speed": _speed, "geofence": _geofence, "fuel": _fuel}[kind]
    if kind == "vehicle" and not vid:
        raise ValueError("Transport tanlanmagan")
    return await fn(session, c, org_name, kind, p)


async def _summary(session, c: Collected, org: str, kind: str, p: dict) -> ReportData:
    cols = [Col("plate", "Davlat raqami"), Col("name", "Nomi"), Col("dist", "Masofa (km)", "km"), Col("trips", "Safarlar", "int"),
            Col("moving", "Harakat vaqti (soat)", "dur"), Col("stopped", "To'xtash vaqti (soat)", "dur"), Col("stops", "To'xtashlar", "int"),
            Col("max", "Maks. tezlik (km/soat)", "kmh"), Col("avg", "O'rt. tezlik (km/soat)", "kmh"), Col("speeding", "Tezlik oshishlari", "int")]
    rows, tot = [], dict(dist=0.0, trips=0, moving=0, stopped=0, stops=0, speeding=0)
    maxs = []
    for vid, v in c.vehicles.items():
        s = vehicle_stats(c, vid)
        rows.append([v.plate_number, v.name or "", s["distance_km"], s["trips"], s["moving_s"], s["stopped_s"], s["stops"], s["max_speed"],
                     s["avg_speed"], s["speeding"]])
        tot["dist"] += s["distance_km"]; tot["trips"] += s["trips"]; tot["moving"] += s["moving_s"]
        tot["stopped"] += s["stopped_s"]; tot["stops"] += s["stops"]; tot["speeding"] += s["speeding"]
        if s["max_speed"] is not None:
            maxs.append(s["max_speed"])
    totals = ["JAMI", "", tot["dist"], tot["trips"], tot["moving"], tot["stopped"], tot["stops"], max(maxs) if maxs else None,
              (tot["dist"] / (tot["moving"] / 3600)) if tot["moving"] else None, tot["speeding"]]
    tables = [Table("Transportlar bo'yicha", cols, rows, totals)]
    chart = None
    if len(c.days) > 1:
        drows = []
        for d in c.days:
            s = day_stats(c, d)
            drows.append([d, s["distance_km"], s["trips"], s["vehicles"], s["moving_s"], s["max_speed"]])
        tables.append(Table("Kunlar bo'yicha", [Col("day", "Sana", "date"), Col("dist", "Masofa (km)", "km"), Col("trips", "Safarlar", "int"),
                                                Col("veh", "Harakatdagi transport", "int"), Col("moving", "Harakat vaqti (soat)", "dur"),
                                                Col("max", "Maks. tezlik (km/soat)", "kmh")], drows,
                            ["JAMI", tot["dist"], tot["trips"], None, tot["moving"], max(maxs) if maxs else None]))
        chart = {"title": "Kunlar bo'yicha masofa", "labels": [r[0].strftime("%d.%m") for r in drows], "values": [round(r[1], 1) for r in drows], "unit": "km"}
    notes = [SPEED_NOTE] if tot["speeding"] == 0 else []
    return ReportData({"daily": "Kunlik hisobot", "weekly": "Haftalik hisobot", "monthly": "Oylik hisobot"}[kind], _sub(org, c.d1, c.d2), tables,
                      notes + _empty_note(c), chart)


def _empty_note(c: Collected) -> list[str]:
    return [] if c.trips else ["Tanlangan davrda safar topilmadi (GPS ma'lumot yo'q yoki transport harakatlanmagan)."]


async def _vehicle(session, c: Collected, org: str, kind: str, p: dict) -> ReportData:
    (vid, v), = c.vehicles.items() if len(c.vehicles) == 1 else [(None, None)]
    if v is None:
        raise ValueError("Transport topilmadi")
    drows = []
    for d in c.days:
        s = day_stats(c, d, vid)
        drows.append([d, s["distance_km"], s["trips"], s["moving_s"], s["stopped_s"], s["stops"], s["max_speed"], s["avg_speed"]])
    st = vehicle_stats(c, vid)
    t_days = Table("Kunlar bo'yicha", [Col("day", "Sana", "date"), Col("dist", "Masofa (km)", "km"), Col("trips", "Safarlar", "int"),
                                       Col("moving", "Harakat vaqti (soat)", "dur"), Col("stopped", "To'xtash vaqti (soat)", "dur"),
                                       Col("stops", "To'xtashlar", "int"), Col("max", "Maks. tezlik (km/soat)", "kmh"), Col("avg", "O'rt. tezlik (km/soat)", "kmh")],
                   drows, ["JAMI", st["distance_km"], st["trips"], st["moving_s"], st["stopped_s"], st["stops"], st["max_speed"], st["avg_speed"]])
    t_trips = _trips_table(c, "Safarlar", with_vehicle=False)
    t_stops = _stops_table(c, "To'xtashlar", with_vehicle=False)
    chart = {"title": "Kunlar bo'yicha masofa", "labels": [r[0].strftime("%d.%m") for r in drows], "values": [round(r[1], 1) for r in drows], "unit": "km"} if len(drows) > 1 else None
    extra = f"Faol kunlar: {st['active_days']}/{len(c.days)}" + (f" · Harakat ulushi: {st['moving_pct']:.0f}%" if st["moving_pct"] is not None else "")
    return ReportData(f"Transport hisoboti: {v.plate_number}", _sub(org, c.d1, c.d2, extra), [t_days, t_trips, t_stops],
                      _empty_note(c), chart)


def _trips_table(c: Collected, title: str, with_vehicle: bool = True) -> Table:
    cols = ([Col("plate", "Transport")] if with_vehicle else []) + [
        Col("driver", "Haydovchi"), Col("start", "Boshlanish", "dt"), Col("end", "Tugash", "dt"), Col("from", "Boshlanish koordinatasi"),
        Col("to", "Tugash koordinatasi"), Col("dist", "Masofa (km)", "km"), Col("dur", "Davomiylik (soat)", "dur"),
        Col("moving", "Harakat vaqti (soat)", "dur"), Col("max", "Maks. tezlik (km/soat)", "kmh"), Col("avg", "O'rt. tezlik (km/soat)", "kmh"),
        Col("stops", "Qisqa to'xtashlar", "int"), Col("note", "Izoh")]
    rows = []
    for t in c.trips:
        note = ", ".join(x for x, f in (("davom etmoqda", t.in_progress), ("ma'lumotda uzilish", t.incomplete)) if f)
        rows.append(([c.vehicles[t.vehicle_id].plate_number] if with_vehicle else []) + [
            c.driver_name(t.driver_id), t.started_at, t.ended_at, f"{t.start_lat:.5f}, {t.start_lon:.5f}", f"{t.end_lat:.5f}, {t.end_lon:.5f}",
            t.distance_km, t.duration_s, t.moving_s, t.max_speed_kmh, t.avg_speed_kmh, t.stops_count, note])
    # JAMI qatori: masofa, davomiylik va harakat vaqti yig'indisi
    tot = [None] * len(cols)
    tot[0] = "JAMI"
    tot[[x.key for x in cols].index("dist")] = sum(t.distance_km for t in c.trips)
    tot[[x.key for x in cols].index("dur")] = sum(t.duration_s for t in c.trips)
    tot[[x.key for x in cols].index("moving")] = sum(t.moving_s for t in c.trips)
    return Table(title, cols, rows, tot if rows else None)


def _stops_table(c: Collected, title: str, with_vehicle: bool = True) -> Table:
    cols = ([Col("plate", "Transport")] if with_vehicle else []) + [Col("arr", "Kelgan vaqt", "dt"), Col("dep", "Ketgan vaqt", "dt"),
                                                                    Col("dur", "Davomiylik (soat)", "dur"), Col("loc", "Joylashuv"), Col("ign", "Dvigatel")]
    rows = []
    for s in c.stops:
        ign = {True: "ishlagan", False: "o'chiq", None: "noma'lum"}[s.ignition_on]
        rows.append(([c.vehicles[s.vehicle_id].plate_number] if with_vehicle else []) +
                    [s.arrived_at, s.departed_at if s.departed_at else "davom etmoqda", s.duration_s, f"{s.lat:.5f}, {s.lon:.5f}", ign])
    tot = [None] * len(cols)
    tot[0] = "JAMI"
    tot[[x.key for x in cols].index("dur")] = sum(s.duration_s for s in c.stops)
    return Table(title, cols, rows, tot if rows else None)


async def _route(session, c: Collected, org: str, kind: str, p: dict) -> ReportData:
    return ReportData("Marshrut (safarlar) hisoboti", _sub(org, c.d1, c.d2), [_trips_table(c, "Safarlar")], _empty_note(c))


async def _stops(session, c: Collected, org: str, kind: str, p: dict) -> ReportData:
    notes = [] if c.stops else ["Tanlangan davrda to'xtash topilmadi."]
    return ReportData("To'xtashlar hisoboti", _sub(org, c.d1, c.d2, "to'xtash = safarlar orasidagi uzoq turish"), [_stops_table(c, "To'xtashlar")], notes)


async def _distance(session, c: Collected, org: str, kind: str, p: dict) -> ReportData:
    cols = [Col("plate", "Davlat raqami")] + [Col(d.isoformat(), d.strftime("%d.%m"), "km") for d in c.days] + [Col("total", "Jami (km)", "km")]
    rows = []
    for vid, v in c.vehicles.items():
        per = [sum(t.distance_km for t in c.trips if t.vehicle_id == vid and t.day == d) for d in c.days]
        rows.append([v.plate_number] + per + [sum(per)])
    tot = ["JAMI"] + [sum(r[i + 1] for r in rows) for i in range(len(c.days))] + [sum(r[-1] for r in rows)]
    chart = None
    if len(c.days) > 1:
        chart = {"title": "Kunlar bo'yicha jami masofa", "labels": [d.strftime("%d.%m") for d in c.days], "values": [round(x, 1) for x in tot[1:-1]], "unit": "km"}
    return ReportData("Masofa hisoboti", _sub(org, c.d1, c.d2), [Table("Transport × kun (km)", cols, rows, tot if rows else None)], _empty_note(c), chart)


async def _driver(session, c: Collected, org: str, kind: str, p: dict) -> ReportData:
    stats = driver_stats(c)
    if p.get("driver_id"):
        did = uuid.UUID(p["driver_id"])
        stats = [s for s in stats if s["driver_id"] == did]
        if did not in c.drivers:
            raise ValueError("Haydovchi topilmadi")
    cols = [Col("name", "Haydovchi"), Col("dist", "Masofa (km)", "km"), Col("trips", "Safarlar", "int"), Col("moving", "Harakat vaqti (soat)", "dur"),
            Col("veh", "Transportlar", "int"), Col("days", "Faol kunlar", "int"), Col("max", "Maks. tezlik (km/soat)", "kmh"),
            Col("avg", "O'rt. tezlik (km/soat)", "kmh"), Col("speeding", "Tezlik oshishlari", "int"),
            Col("in_shift", "Smena ichida (km)", "km"), Col("out_shift", "Smenadan tashqari (km)", "km")]
    rows = [[s["name"], s["distance_km"], s["trips"], s["moving_s"], s["vehicles"], s["active_days"], s["max_speed"], s["avg_speed"], s["speeding"],
             s["in_shift_km"], s["outside_shift_km"]] for s in stats]
    notes = ["Safar haydovchiga boshlanish vaqtidagi biriktirish bo'yicha tegishli (transport–haydovchi tarixi).",
             "Smena ustunlari faqat ish smenasi belgilangan haydovchilar uchun; safar smenaga boshlanish vaqti bo'yicha kiritiladi.", SPEED_NOTE]
    tot = ["JAMI", sum(r[1] for r in rows), sum(r[2] for r in rows), sum(r[3] for r in rows), None, None, None, None, sum(r[8] for r in rows),
           sum(r[9] or 0 for r in rows), sum(r[10] or 0 for r in rows)] if rows else None
    return ReportData("Haydovchilar hisoboti", _sub(org, c.d1, c.d2), [Table("Haydovchilar bo'yicha", cols, rows, tot)], notes + _empty_note(c))


async def _speed(session, c: Collected, org: str, kind: str, p: dict) -> ReportData:
    cols = [Col("plate", "Transport"), Col("driver", "Haydovchi"), Col("at", "Vaqt", "dt"), Col("speed", "Tezlik (km/soat)", "kmh"),
            Col("limit", "Chegara (km/soat)", "kmh"), Col("loc", "Joylashuv")]
    rows = [[c.vehicles[e.vehicle_id].plate_number, c.driver_name(c.driver_at(e.vehicle_id, e.at)), e.at, (e.data or {}).get("speed_kmh"),
             (e.data or {}).get("limit_kmh"), f"{e.lat:.5f}, {e.lon:.5f}" if e.lat is not None else ""] for e in c.speed_events]
    per = defaultdict(int)
    for e in c.speed_events:
        per[e.vehicle_id] += 1
    t2 = Table("Transportlar bo'yicha", [Col("plate", "Transport"), Col("n", "Oshishlar soni", "int")],
               [[c.vehicles[v].plate_number, n] for v, n in sorted(per.items(), key=lambda x: -x[1])], ["JAMI", len(rows)] if rows else None)
    return ReportData("Tezlik qoidabuzarliklari", _sub(org, c.d1, c.d2), [Table("Hodisalar", cols, rows), t2], [SPEED_NOTE])


async def _geofence(session, c: Collected, org: str, kind: str, p: dict) -> ReportData:
    start, _ = tsvc.day_bounds(c.d1)
    _, end = tsvc.day_bounds(c.d2)
    q = select(GeofenceEvent).where(GeofenceEvent.organization_id == c.org_id, GeofenceEvent.at >= start, GeofenceEvent.at < end,
                                    GeofenceEvent.vehicle_id.in_(list(c.vehicles) or [uuid.uuid4()])).order_by(GeofenceEvent.at)
    evs = list((await session.execute(q)).scalars())
    fences = {g.id: g for g in (await session.execute(select(Geofence).where(Geofence.organization_id == c.org_id))).scalars()}
    agg: dict[tuple, dict] = defaultdict(lambda: {"enters": 0, "exits": 0, "inside": 0})
    for e in evs:
        a = agg[(e.geofence_id, e.vehicle_id)]
        if e.kind == "enter":
            a["enters"] += 1
        else:
            a["exits"] += 1
            a["inside"] += e.duration_s or 0
    rows = [[fences[g].name if g in fences else "?", c.vehicles[v].plate_number, a["enters"], a["exits"], a["inside"],
             (a["inside"] / a["exits"]) if a["exits"] else None] for (g, v), a in sorted(agg.items(), key=lambda x: (fences[x[0][0]].name if x[0][0] in fences else "", c.vehicles[x[0][1]].plate_number))]
    t1 = Table("Geozona × transport", [Col("g", "Geozona"), Col("v", "Transport"), Col("en", "Kirishlar", "int"), Col("ex", "Chiqishlar", "int"),
                                        Col("in", "Zonada o'tkazilgan vaqt (soat)", "dur"), Col("avg", "O'rtacha tashrif (soat)", "dur")],
               rows, ["JAMI", "", sum(r[2] for r in rows), sum(r[3] for r in rows), sum(r[4] for r in rows), None] if rows else None)
    t2 = Table("Hodisalar", [Col("at", "Vaqt", "dt"), Col("g", "Geozona"), Col("v", "Transport"), Col("k", "Hodisa"), Col("dur", "Zonada (soat)", "dur"),
                              Col("sch", "Jadval ichida")],
               [[e.at, fences[e.geofence_id].name if e.geofence_id in fences else "?", c.vehicles[e.vehicle_id].plate_number,
                 "kirdi" if e.kind == "enter" else "chiqdi", e.duration_s, "ha" if e.in_schedule else "yo'q"] for e in evs])
    notes = ["«Zonada o'tkazilgan vaqt» faqat tugallangan tashriflar (chiqish qayd etilgan) bo'yicha."] + ([] if evs else ["Tanlangan davrda geozona hodisasi yo'q."])
    return ReportData("Geozona hisoboti", _sub(org, c.d1, c.d2), [t1, t2], notes)


async def _fuel(session, c: Collected, org: str, kind: str, p: dict) -> ReportData:
    from routers.fuel import fleet_summary
    fs = await fleet_summary(session, c.org_id, c.d1, c.d2, uuid.UUID(p["vehicle_id"]) if p.get("vehicle_id") else None)
    cols = [Col("plate", "Transport"), Col("start", "Davr boshida (l)", "l"), Col("end", "Davr oxirida (l)", "l"), Col("ref", "Quyilgan (l)", "l"),
            Col("refn", "Quyishlar", "int"), Col("dr", "Kamaygan (l)", "l"), Col("drn", "Kamayishlar", "int"), Col("cons", "Sarf (l)", "l"),
            Col("dist", "Masofa (km)", "km"), Col("l100", "Sarf (l/100 km)", "l")]
    rows = [[r["plate_number"], r["start_l"], r["end_l"], r["refueled_l"], r["refuels"], r["drained_l"], r["drains"], r["consumed_l"], r["distance_km"],
             r["l_per_100km"]] for r in fs["vehicles"]]
    t = fs["totals"]
    tot = ["JAMI", None, None, t["refueled_l"], sum(r[4] for r in rows), t["drained_l"], sum(r[6] for r in rows), t["consumed_l"], t["distance_km"], t["l_per_100km"]] if rows else None
    ev = Table("Quyish va kamayish hodisalari", [Col("plate", "Transport"), Col("kind", "Hodisa"), Col("at", "Boshlanish", "dt"), Col("end", "Tugash", "dt"),
                                                  Col("l", "Litr", "l"), Col("b", "Oldin (l)", "l"), Col("a", "Keyin (l)", "l")],
               [[e["plate_number"], "quyildi" if e["kind"] == "refuel" else "kamaydi", datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"]),
                 e["liters"], e["before"], e["after"]] for e in fs["events"]])
    notes = [fs["note"], "Sarf = (davr boshidagi − oxiridagi daraja) + quyilgan − kamaygan (oqish/o'g'irlik hodisalari dvigatel sarfiga kirmaydi). "
             "Quyish/kamayish faqat transport turgan paytda baholanadi."]
    if fs["uncalibrated"]:
        notes.append("Kalibrovkasi yo'q (hisobga olinmadi): " + ", ".join(fs["uncalibrated"]))
    if not rows and not fs["uncalibrated"]:
        notes.append("Yoqilg'i datchigi sozlangan transport yo'q (Yoqilg'i bo'limida manba va kalibrovka kiriting).")
    return ReportData("Yoqilg'i hisoboti", _sub(org, c.d1, c.d2), [Table("Transportlar bo'yicha", cols, rows, tot), ev], notes)


async def _devices(session: AsyncSession, org_id: uuid.UUID, org: str) -> ReportData:
    now = datetime.now(timezone.utc)
    devs = list((await session.execute(select(Device).where(Device.organization_id == org_id, Device.archived_at.is_(None)).order_by(Device.imei))).scalars())
    plates = {v.id: v.plate_number for v in (await session.execute(select(Vehicle).where(Vehicle.organization_id == org_id))).scalars()}
    since = now - timedelta(hours=24)
    pk: dict[str, dict[str, int]] = defaultdict(dict)
    for imei, res, n in (await session.execute(select(RawPacket.imei, RawPacket.result, func.count()).where(RawPacket.received_at >= since)
                                              .group_by(RawPacket.imei, RawPacket.result))).all():
        pk[imei][res] = n
    label = {"online": "online", "stale": "eskirgan", "offline": "offline"}
    rows = []
    for d in devs:
        st = classify(d.last_seen_at, now, settings.online_max_minutes, settings.stale_max_minutes)
        ok = pk.get(d.imei, {}).get("ok", 0)
        bad = sum(v for k, v in pk.get(d.imei, {}).items() if k != "ok")
        rows.append([d.imei, d.manufacturer or "", d.model or "", d.protocol or "", plates.get(d.vehicle_id, "biriktirilmagan"),
                     label[st], d.last_seen_at, f"{d.last_lat:.5f}, {d.last_lon:.5f}" if d.last_lat is not None else "", ok, bad])
    cols = [Col("imei", "IMEI"), Col("man", "Ishlab chiqaruvchi"), Col("model", "Model"), Col("proto", "Protokol"), Col("veh", "Transport"),
            Col("st", "Aloqa holati"), Col("seen", "Oxirgi aloqa", "dt"), Col("loc", "Oxirgi koordinata"), Col("ok", "Paketlar 24 s (yaxshi)", "int"),
            Col("bad", "Paketlar 24 s (xato)", "int")]
    cnt = defaultdict(int)
    for r in rows:
        cnt[r[6]] += 1
    summary = Table("Holat bo'yicha", [Col("s", "Holat"), Col("n", "Qurilmalar", "int")], [[k, v] for k, v in cnt.items()], ["JAMI", len(rows)] if rows else None)
    return ReportData("GPS qurilmalar hisoboti", f"{org} · holat: {datetime.now(tsvc.TASHKENT).strftime('%d.%m.%Y %H:%M')}", [Table("Qurilmalar", cols, rows), summary],
                      ["Holat hisobot yaratilgan paytdagi oxirgi aloqa bo'yicha; paket statistikasi `raw_packets` jurnalidan (jurnal rejimi «errors» bo'lsa yaxshi paketlar sanalmaydi)."])
