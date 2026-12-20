"""Safar va to'xtashlarni aniqlash: sof funksiyalar (DB yo'q), formulalar docs/FORMULAS.md da.

Qoidalar (TripRules, tashkilot darajasida sozlanadi):
  moving_speed_kmh     nuqta "harakatda" deb hisoblanadigan tezlik (hisobot qilingan, bo'lmasa nuqtalar orasidan hisoblangan)
  min_stop_seconds     shuncha vaqt turib qolsa safar tugaydi va "to'xtash" yoziladi
  min_trip_distance_m  undan qisqa "safar" GPS siljishi (drift) deb tashlanadi
  min_trip_duration_s  undan qisqa safar tashlanadi
  max_gap_seconds      ma'lumotda shundan katta uzilish bo'lsa safar ikkiga bo'linadi (uzilish ichidagi masofa hisoblanmaydi)
  pause_min_seconds    safar ichidagi qisqa to'xtash hisoblanishi uchun minimal davomiylik
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

MAX_PLAUSIBLE_KMH = 350.0      # nuqtalar orasidagi hisoblangan tezlik shundan oshsa: sakrash, segment hisobga olinmaydi
NOISE_FLOOR_M = 10.0           # GPS shovqini: undan qisqa segment masofaga qo'shilmaydi


@dataclass(frozen=True)
class TripRules:
    moving_speed_kmh: float = 3.0
    min_stop_seconds: int = 300
    min_trip_distance_m: float = 300.0
    min_trip_duration_s: int = 60
    max_gap_seconds: int = 1800
    pause_min_seconds: int = 60

    def hash(self) -> str:
        return hashlib.sha1(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:16]


@dataclass
class Pt:
    t: datetime
    lat: float
    lon: float
    speed: float | None = None
    ignition: bool | None = None


@dataclass
class TripResult:
    started_at: datetime
    ended_at: datetime
    start_lat: float
    start_lon: float
    end_lat: float
    end_lon: float
    distance_m: float
    duration_s: int
    moving_s: int
    max_speed_kmh: float | None
    avg_speed_kmh: float | None
    stops_count: int
    in_progress: bool
    incomplete: bool
    point_count: int
    first_idx: int
    last_idx: int
    extent_m: float = 0.0   # boshlanish nuqtasidan eng uzoq masofa (drift'ni safardan ajratish uchun)


@dataclass
class StopResult:
    arrived_at: datetime
    departed_at: datetime | None
    duration_s: int
    lat: float
    lon: float
    ignition_on: bool | None


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 * math.asin(math.sqrt(a))


def _clean(points: list[Pt]) -> list[Pt]:
    """Vaqt bo'yicha tartiblash va takroriy vaqtlarni olib tashlash."""
    out: list[Pt] = []
    for p in sorted(points, key=lambda x: x.t):
        if out and p.t == out[-1].t:
            continue
        out.append(p)
    return out


def _seg(a: Pt, b: Pt) -> tuple[float, float, float]:
    """(masofa m, dt s, hisoblangan tezlik km/soat)"""
    d = haversine_m(a.lat, a.lon, b.lat, b.lon)
    dt = (b.t - a.t).total_seconds()
    return d, dt, (d / dt * 3.6 if dt > 0 else 0.0)


def detect(points: list[Pt], rules: TripRules, now: datetime | None = None,
           online_seconds: int = 300) -> tuple[list[TripResult], list[StopResult]]:
    pts = _clean(points)
    n = len(pts)
    if n == 0:
        return [], []

    # 1) har nuqta harakatdami
    moving = [False] * n
    for i, p in enumerate(pts):
        speed = p.speed
        if speed is None and i > 0:
            d, dt, v = _seg(pts[i - 1], p)
            speed = v if 0 < dt <= rules.max_gap_seconds and v <= MAX_PLAUSIBLE_KMH else 0.0
        moving[i] = (speed or 0.0) >= rules.moving_speed_kmh

    gap = lambda i: (pts[i].t - pts[i - 1].t).total_seconds() > rules.max_gap_seconds  # noqa: E731

    # 2) nomzod safarlar: [a, b] indekslar, incomplete bayrog'i
    cands: list[tuple[int, int, bool]] = []
    in_trip = False
    start = last_move = 0
    stat_since: int | None = None
    incomplete = False
    for i in range(n):
        if i > 0 and gap(i):
            if in_trip:  # uzilish: safarni oxirgi nuqtada yopamiz
                cands.append((start, i - 1, True))
            in_trip, stat_since, incomplete = False, None, False
        if moving[i]:
            if not in_trip:
                in_trip = True
                incomplete = False
                start = i - 1 if (i > 0 and not gap(i) and not moving[i - 1]) else i
            last_move, stat_since = i, None
        elif in_trip:
            if stat_since is None:
                stat_since = i
            if (pts[i].t - pts[stat_since].t).total_seconds() >= rules.min_stop_seconds:
                cands.append((start, stat_since, False))  # kelgan joy: to'xtash boshlangan birinchi nuqta
                in_trip, stat_since = False, None
    if in_trip:
        cands.append((start, stat_since if stat_since is not None else last_move, False))

    # 3) metrikalar va filtr
    trips: list[TripResult] = []
    for a, b, inc in cands:
        r = _metrics(pts, moving, a, b, rules, inc)
        # extent: joyida tebranib yurgan GPS (drift) uzun yo'l yig'sa ham haqiqiy safar emas
        if (r.distance_m >= rules.min_trip_distance_m and r.duration_s >= rules.min_trip_duration_s
                and r.extent_m >= rules.min_trip_distance_m / 2):
            trips.append(r)
    if trips and now is not None:
        # Davom etmoqda: oxirgi nuqta yangi va safar tugaganiga hali min_stop vaqti o'tmagan (to'xtash tasdiqlanmagan)
        last = trips[-1]
        tail = (pts[-1].t - last.ended_at).total_seconds()
        last.in_progress = (not last.incomplete and (now - pts[-1].t).total_seconds() <= online_seconds
                            and tail < rules.min_stop_seconds)

    stops = _stops(pts, trips, rules)
    return trips, stops


def _metrics(pts: list[Pt], moving: list[bool], a: int, b: int, rules: TripRules, incomplete: bool) -> TripResult:
    dist = 0.0
    moving_s = 0.0
    max_speed: float | None = None
    for j in range(a + 1, b + 1):
        d, dt, v = _seg(pts[j - 1], pts[j])
        if dt <= 0 or dt > rules.max_gap_seconds or v > MAX_PLAUSIBLE_KMH:
            continue  # uzilish yoki sakrash: masofaga qo'shilmaydi
        if d >= NOISE_FLOOR_M:
            dist += d
        if moving[j]:
            moving_s += dt
    for j in range(a, b + 1):
        s = pts[j].speed
        if s is None and j > a:
            _, dt, v = _seg(pts[j - 1], pts[j])
            s = v if 0 < dt <= rules.max_gap_seconds and v <= MAX_PLAUSIBLE_KMH else None
        if s is not None and (max_speed is None or s > max_speed):
            max_speed = s
    # qisqa to'xtashlar: safar chegarasiga tegmaydigan, pause_min_seconds dan uzun harakatsiz oraliqlar
    pauses = 0
    j = a
    while j <= b:
        if not moving[j] and j > a:
            k = j
            while k + 1 <= b and not moving[k + 1]:
                k += 1
            if k < b and (pts[k].t - pts[j].t).total_seconds() >= rules.pause_min_seconds:
                pauses += 1
            j = k + 1
        else:
            j += 1
    extent = max(haversine_m(pts[a].lat, pts[a].lon, pts[j].lat, pts[j].lon) for j in range(a, b + 1))
    duration = int((pts[b].t - pts[a].t).total_seconds())
    avg = (dist / 1000) / (moving_s / 3600) if moving_s > 0 else None
    return TripResult(
        started_at=pts[a].t, ended_at=pts[b].t, start_lat=pts[a].lat, start_lon=pts[a].lon,
        end_lat=pts[b].lat, end_lon=pts[b].lon, distance_m=dist, duration_s=duration, moving_s=int(moving_s),
        max_speed_kmh=max_speed, avg_speed_kmh=avg, stops_count=pauses, in_progress=False, incomplete=incomplete,
        point_count=b - a + 1, first_idx=a, last_idx=b, extent_m=extent)


def _stops(pts: list[Pt], trips: list[TripResult], rules: TripRules) -> list[StopResult]:
    """To'xtashlar = saqlangan safarlar orasidagi (va kun boshi/oxiridagi) harakatsiz oraliqlar."""
    out: list[StopResult] = []
    n = len(pts)
    spans: list[tuple[int, int | None]] = []
    if not trips:
        spans.append((0, None))
    else:
        if trips[0].first_idx > 0:
            spans.append((0, trips[0].first_idx))
        for t0, t1 in zip(trips, trips[1:]):
            spans.append((t0.last_idx, t1.first_idx))
        spans.append((trips[-1].last_idx, None))
    for a, b in spans:
        end = (n - 1) if b is None else b
        # ma'lumot uzilishi: birinchi katta uzilishgacha bo'lgan qismigina to'xtash
        k = a
        while k < end and (pts[k + 1].t - pts[k].t).total_seconds() <= rules.max_gap_seconds:
            k += 1
        cut = k < end
        dep_idx = k
        dur = (pts[dep_idx].t - pts[a].t).total_seconds()
        if dur < rules.min_stop_seconds:
            continue
        ongoing = b is None and not cut
        ign = [p.ignition for p in pts[a:dep_idx + 1] if p.ignition is not None]
        out.append(StopResult(arrived_at=pts[a].t, departed_at=None if ongoing else pts[dep_idx].t, duration_s=int(dur),
                              lat=pts[a].lat, lon=pts[a].lon, ignition_on=(any(ign) if ign else None)))
    return out


# ---------- marshrutni soddalashtirish (Ramer–Douglas–Peucker) ----------
def _xy(lat: float, lon: float, lat0: float) -> tuple[float, float]:
    return lon * math.cos(math.radians(lat0)) * 111_320.0, lat * 110_540.0


def _rdp_indices(xy: list[tuple[float, float]], eps: float) -> list[int]:
    keep = [False] * len(xy)
    keep[0] = keep[-1] = True
    stack = [(0, len(xy) - 1)]
    while stack:
        s, e = stack.pop()
        if e <= s + 1:
            continue
        (x1, y1), (x2, y2) = xy[s], xy[e]
        dx, dy = x2 - x1, y2 - y1
        norm = math.hypot(dx, dy)
        best, bi = -1.0, -1
        for i in range(s + 1, e):
            px, py = xy[i]
            d = math.hypot(px - x1, py - y1) if norm == 0 else abs(dy * (px - x1) - dx * (py - y1)) / norm
            if d > best:
                best, bi = d, i
        if best > eps:
            keep[bi] = True
            stack.append((s, bi))
            stack.append((bi, e))
    return [i for i, k in enumerate(keep) if k]


def downsample(coords: list[tuple[float, float]], max_points: int) -> list[int]:
    """`coords` (lat, lon) dan eng ko'pi bilan max_points ta indeks qaytaradi; birinchi va oxirgi doim saqlanadi."""
    n = len(coords)
    if n <= max_points:
        return list(range(n))
    lat0 = sum(c[0] for c in coords) / n
    xy = [_xy(lat, lon, lat0) for lat, lon in coords]
    eps = 2.0
    for _ in range(14):
        idx = _rdp_indices(xy, eps)
        if len(idx) <= max_points:
            return idx
        eps *= 2
    step = n / max_points  # zaxira: tekis tanlash
    return sorted({0, n - 1, *(int(i * step) for i in range(max_points))})
