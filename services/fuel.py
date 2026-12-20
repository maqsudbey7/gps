"""Yoqilg'i: kalibrovka (xom qiymat -> litr), silliqlash, quyish/kamayish aniqlash, sarf. Formulalar: docs/FORMULAS.md ("Yoqilg'i").

Qoidalar:
  * Kalibrovkasiz litr HECH QACHON ko'rsatilmaydi (faqat xom qiymat).
  * Kalibrovka diapazonidan tashqari xom qiymat (±2% bardoshlik) litrga aylantirilmaydi (ekstrapolyatsiya yo'q): None.
  * Quyish/kamayish faqat TURGAN joyda (tezlik <= 5 km/soat) aniqlanadi: harakatdagi tebranish (to'lqinlanish) yolg'on hodisa bermasin.
"""
from __future__ import annotations

import statistics
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models import FuelSensor, GpsPoint
from services import trips as tsvc

STILL_KMH = 5.0
MAX_SEGMENT_GAP = timedelta(hours=6)
RANGE_TOLERANCE = 0.02
MAX_CALIBRATION_POINTS = 64


@dataclass
class FuelPoint:
    t: datetime
    raw: float | None
    speed: float | None
    liters: float | None = None     # kalibrovka + silliqlashdan keyin


@dataclass
class FuelEvent:
    kind: str                       # refuel | drain
    start: datetime
    end: datetime
    liters: float
    before: float
    after: float


def validate_calibration(points: list, capacity: float | None) -> list[tuple[float, float]]:
    """[[xom, litr], ...] -> xom bo'yicha tartiblangan juftliklar. Bo'sh ro'yxat ruxsat (faqat xom rejim)."""
    if not points:
        return []
    if len(points) < 2 or len(points) > MAX_CALIBRATION_POINTS:
        raise ValueError(f"Kalibrovka jadvali 2 dan {MAX_CALIBRATION_POINTS} gacha nuqtadan iborat bo'lishi kerak")
    pairs: list[tuple[float, float]] = []
    for p in points:
        if (not isinstance(p, (list, tuple)) or len(p) != 2 or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in p)
                or any(x != x or abs(x) > 1e9 for x in p)):
            raise ValueError("Kalibrovka nuqtasi [xom_qiymat, litr] sonlari bo'lishi kerak")
        if p[1] < 0:
            raise ValueError("Litr manfiy bo'lishi mumkin emas")
        pairs.append((float(p[0]), float(p[1])))
    pairs.sort()
    raws = [r for r, _ in pairs]
    if len(set(raws)) != len(raws):
        raise ValueError("Kalibrovkada bir xil xom qiymat takrorlanmasin")
    ls = [l for _, l in pairs]
    inc, dec = all(a <= b for a, b in zip(ls, ls[1:])), all(a >= b for a, b in zip(ls, ls[1:]))
    if not (inc or dec) or len(set(ls)) < 2:
        raise ValueError("Litr qiymatlari xom qiymat bo'yicha bir tomonga monoton o'zgarishi kerak")
    if capacity and max(ls) > capacity * 1.05:
        raise ValueError("Kalibrovkadagi eng katta litr bak hajmidan oshib ketgan")
    return pairs


def to_liters(raw: float | None, table: list[tuple[float, float]]) -> float | None:
    if raw is None or len(table) < 2:
        return None
    lo, hi = table[0][0], table[-1][0]
    tol = (hi - lo) * RANGE_TOLERANCE
    if raw < lo - tol or raw > hi + tol:
        return None                                  # diapazondan tashqari: taxmin qilmaymiz
    raw = min(max(raw, lo), hi)
    for (r0, l0), (r1, l1) in zip(table, table[1:]):
        if r0 <= raw <= r1:
            return l0 + (l1 - l0) * (raw - r0) / (r1 - r0)
    return None


def smooth(values: list[float | None], window: int) -> list[float | None]:
    """Izchil (trailing) mediana: oxirgi `window` ta mavjud qiymat medianasi."""
    out: list[float | None] = []
    buf: list[float] = []
    for v in values:
        if v is None:
            out.append(None)
            continue
        buf.append(v)
        if len(buf) > window:
            buf.pop(0)
        out.append(statistics.median(buf))
    return out


def analyze(points: list[FuelPoint], table: list[tuple[float, float]], window: int, refuel_min: float, drain_min: float) -> list[FuelEvent]:
    """Silliqlangan litr qatorini to'ldiradi (points[i].liters) va quyish/kamayish hodisalarini qaytaradi."""
    points.sort(key=lambda p: p.t)
    for p, v in zip(points, smooth([to_liters(p.raw, table) for p in points], max(window, 1))):
        p.liters = v
    events: list[FuelEvent] = []
    seg: list[FuelPoint] = []

    def close() -> None:
        if len(seg) >= 4:
            # segment chekkalarini baholash uchun nuqtalar soni segment uzunligiga mutanosib (shovqinga chidamlilik): 3..15
            k = min(max(3, len(seg) // 4), len(seg) // 2, 15)
            a, b = statistics.median(p.liters for p in seg[:k]), statistics.median(p.liters for p in seg[-k:])
            d = b - a
            if d >= refuel_min:
                events.append(FuelEvent("refuel", seg[0].t, seg[-1].t, d, a, b))
            elif d <= -drain_min:
                events.append(FuelEvent("drain", seg[0].t, seg[-1].t, -d, a, b))
        seg.clear()

    for p in points:
        if p.liters is None:
            continue
        still = p.speed is not None and p.speed <= STILL_KMH
        if not still or (seg and p.t - seg[-1].t > MAX_SEGMENT_GAP):
            close()
        if still:
            seg.append(p)
    close()
    return events


def summarize(points: list[FuelPoint], events: list[FuelEvent], distance_km: float) -> dict:
    lv = [p for p in points if p.liters is not None]
    if not lv:
        return {"start_l": None, "end_l": None, "refueled_l": 0.0, "drained_l": 0.0, "consumed_l": None, "distance_km": distance_km, "l_per_100km": None,
                "refuels": 0, "drains": 0}
    start, end = lv[0].liters, lv[-1].liters
    refueled = sum(e.liters for e in events if e.kind == "refuel")
    drained = sum(e.liters for e in events if e.kind == "drain")
    left_tank = start - end + refueled                   # baktan chiqqan jami yoqilg'i
    consumed = max(left_tank - drained, 0.0)              # dvigatel sarfi = jami chiqqan - kamayish (oqish/o'g'irlik) hodisalari
    return {"start_l": start, "end_l": end, "refueled_l": refueled, "drained_l": drained, "consumed_l": consumed, "distance_km": distance_km,
            "l_per_100km": (consumed / distance_km * 100) if distance_km >= 1 else None,
            "refuels": sum(1 for e in events if e.kind == "refuel"), "drains": sum(1 for e in events if e.kind == "drain")}


def decimate(points: list[FuelPoint], n: int) -> list[FuelPoint]:
    if len(points) <= n:
        return points
    step = len(points) / n
    return [points[min(int(i * step), len(points) - 1)] for i in range(n)] + ([points[-1]] if points else [])


# ---------------- ma'lumotlar bazasi bilan ----------------
def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


async def load_points(session: AsyncSession, vehicle_id: uuid.UUID, source: str, start: datetime, end: datetime) -> list[FuelPoint]:
    rows = (await session.execute(select(GpsPoint).where(GpsPoint.vehicle_id == vehicle_id, GpsPoint.gps_time >= start, GpsPoint.gps_time < end)
                                  .order_by(GpsPoint.gps_time))).scalars().all()
    return [FuelPoint(tsvc.utc(r.gps_time), _num((r.sensors or {}).get(source)), r.speed_kmh) for r in rows
            if not (r.sensors or {}).get("suspect_jump")]


async def vehicle_analysis(session: AsyncSession, sensor: FuelSensor, start: datetime, end: datetime, distance_km: float = 0.0) -> dict:
    pts = await load_points(session, sensor.vehicle_id, sensor.source, start, end)
    table = validate_calibration(sensor.calibration or [], sensor.tank_capacity_l)
    calibrated = len(table) >= 2
    events = analyze(pts, table, sensor.smoothing, sensor.refuel_min_l, sensor.drain_min_l) if calibrated else []
    return {"points": pts, "events": events, "calibrated": calibrated, "summary": summarize(pts, events, distance_km) if calibrated else None}


def overuse(summary: dict | None, norm: float | None, pct: float, min_km: float) -> dict | None:
    """Haqiqiy sarf me'yordan `pct`% dan ortiq bo'lsa natija (aks holda None). Masofa `min_km` dan kam bo'lsa baholanmaydi (shovqin).
    Sarf = (boshlang'ich - oxirgi) + quyilgan - kamaygan: harakat paytida yo'qolgan yoqilg'i ham shunga kiradi (oqish/o'g'irlik ham)."""
    if not summary or not norm or norm <= 0 or summary.get("l_per_100km") is None or summary["distance_km"] < min_km:
        return None
    actual = summary["l_per_100km"]
    over = (actual / norm - 1) * 100
    if over <= pct:
        return None
    expected = norm * summary["distance_km"] / 100
    return {"actual_l100": actual, "norm_l100": norm, "over_pct": over, "distance_km": summary["distance_km"],
            "consumed_l": summary["consumed_l"], "expected_l": expected, "extra_l": summary["consumed_l"] - expected}


async def distance_between(session: AsyncSession, vehicle_id: uuid.UUID, start: datetime, end: datetime) -> float:
    """GPS nuqtalari bo'yicha bosib o'tilgan masofa (km); GPS sakrashlari (>200 km/soat) hisobga olinmaydi."""
    from gps_gateway.ingest import haversine_km
    rows = (await session.execute(select(GpsPoint.gps_time, GpsPoint.lat, GpsPoint.lon).where(
        GpsPoint.vehicle_id == vehicle_id, GpsPoint.gps_time >= start, GpsPoint.gps_time < end).order_by(GpsPoint.gps_time))).all()
    total, prev = 0.0, None
    for t, la, lo in rows:
        if prev is not None:
            d = haversine_km(prev[1], prev[2], la, lo)
            dt_h = (t - prev[0]).total_seconds() / 3600
            if dt_h > 0 and d / dt_h <= 200:
                total += d
        prev = (t, la, lo)
    return total


async def detect_sources(session: AsyncSession, vehicle_id: uuid.UUID, days: int = 7, limit: int = 300) -> list[dict]:
    """Oxirgi nuqtalardagi sonli IO kalitlari: foydalanuvchi qaysi biri yoqilg'i datchigi ekanini tanlaydi (biz taxmin qilmaymiz)."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (await session.execute(select(GpsPoint.sensors).where(GpsPoint.vehicle_id == vehicle_id, GpsPoint.gps_time >= since)
                                  .order_by(GpsPoint.gps_time.desc()).limit(limit))).scalars().all()
    agg: dict[str, dict] = {}
    for s in rows:
        for k, v in (s or {}).items():
            n = _num(v)
            if k.startswith("io_") and n is not None:
                a = agg.setdefault(k, {"key": k, "last": n, "min": n, "max": n, "count": 0})
                a["min"], a["max"], a["count"] = min(a["min"], n), max(a["max"], n), a["count"] + 1
    return sorted(agg.values(), key=lambda a: (-a["count"], a["key"]))[:30]
