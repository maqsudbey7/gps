"""Geozona geometriyasi (lokal tekis proyeksiya, metrlarda). Kichik hududlar (≤ yuzlab km) uchun aniq."""
from __future__ import annotations

import math

M_PER_DEG_LAT = 111_195.0


def _xy(lat: float, lon: float, lat0: float) -> tuple[float, float]:
    return lon * math.cos(math.radians(lat0)) * M_PER_DEG_LAT, lat * M_PER_DEG_LAT


def point_in_polygon(lat: float, lon: float, poly: list[list[float]]) -> bool:
    lat0 = lat
    x, y = _xy(lat, lon, lat0)
    pts = [_xy(p[0], p[1], lat0) for p in poly]
    inside = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _seg_dist(px, py, ax, ay, bx, by) -> float:
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def dist_to_polygon_edge_m(lat: float, lon: float, poly: list[list[float]]) -> float:
    x, y = _xy(lat, lon, lat)
    pts = [_xy(p[0], p[1], lat) for p in poly]
    return min(_seg_dist(x, y, *pts[i], *pts[(i + 1) % len(pts)]) for i in range(len(pts)))


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 * math.asin(math.sqrt(a))


def signed_distance_m(shape: str, lat: float, lon: float, *, center: tuple[float, float] | None = None,
                      radius_m: float | None = None, polygon: list[list[float]] | None = None) -> float:
    """Chegaragacha masofa: manfiy = ichkarida, musbat = tashqarida (metr)."""
    if shape == "circle":
        assert center is not None and radius_m is not None
        return haversine_m(lat, lon, center[0], center[1]) - radius_m
    assert polygon is not None
    d = dist_to_polygon_edge_m(lat, lon, polygon)
    return -d if point_in_polygon(lat, lon, polygon) else d


def _ccw(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_intersect(p1, p2, p3, p4) -> bool:
    d1, d2, d3, d4 = _ccw(p3, p4, p1), _ccw(p3, p4, p2), _ccw(p1, p2, p3), _ccw(p1, p2, p4)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 * d2 != 0 and d3 * d4 != 0


def polygon_self_intersects(poly: list[list[float]]) -> bool:
    lat0 = sum(p[0] for p in poly) / len(poly)
    pts = [_xy(p[0], p[1], lat0) for p in poly]
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i or (j + 1) % n == i or (i + 1) % n == j:
                continue  # qo'shni qirralar
            if _segments_intersect(a, b, pts[j], pts[(j + 1) % n]):
                return True
    return False


def polygon_area_m2(poly: list[list[float]]) -> float:
    lat0 = sum(p[0] for p in poly) / len(poly)
    pts = [_xy(p[0], p[1], lat0) for p in poly]
    return abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))) / 2
