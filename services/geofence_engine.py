"""Geozona kirish/chiqish holat mashinasi (sof funksiya) — GPS xatosidan yolg'on hodisalarni kamaytirish.

Qoidalar:
  * Gisterezis: nuqta chegaradan kamida `hysteresis_m` ichkarida bo'lsa "ishonchli ichkarida", kamida shuncha tashqarida
    bo'lsa "ishonchli tashqarida". Oralig'idagi (noaniq) nuqtalar holatni o'zgartirmaydi va kutilayotgan o'tishni bekor qiladi.
  * Tasdiqlash (debounce): o'tish uchun ketma-ket `confirm_points` ta ishonchli nuqta kerak. Hodisa vaqti va joyi
    — birinchi tasdiqlovchi nuqta.
  * Birinchi ko'rilgan nuqtada hodisa chiqmaydi (faqat boshlang'ich holat belgilanadi).
  * Vaqti oldingi nuqtadan eski yoki teng nuqtalar e'tiborsiz (kech paketlar tartibni buzmasin).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class FenceState:
    inside: bool
    since: datetime
    pending_inside: bool | None = None
    pending_count: int = 0
    pending_first_at: datetime | None = None
    pending_lat: float | None = None
    pending_lon: float | None = None
    last_point_at: datetime | None = None


@dataclass
class Transition:
    kind: str            # enter | exit
    at: datetime
    lat: float
    lon: float
    duration_s: int | None   # exit'da: ichkarida o'tkazgan vaqt


def step(state: FenceState | None, t: datetime, lat: float, lon: float, signed_m: float, hysteresis_m: float,
         confirm_points: int) -> tuple[FenceState, Transition | None]:
    if state is None:
        return FenceState(inside=signed_m < 0, since=t, last_point_at=t), None
    if state.last_point_at is not None and t <= state.last_point_at:
        return state, None
    state.last_point_at = t

    h = max(hysteresis_m, 0.0)
    if signed_m <= -h and signed_m < 0:
        target: bool | None = True
    elif signed_m >= h and signed_m > 0:
        target = False
    else:
        target = None                       # noaniq zona (gisterezis oralig'i yoki aynan chegarada)

    if target is None or target == state.inside:
        state.pending_inside, state.pending_count, state.pending_first_at = None, 0, None
        state.pending_lat = state.pending_lon = None
        return state, None

    if state.pending_inside == target:
        state.pending_count += 1
    else:
        state.pending_inside, state.pending_count = target, 1
        state.pending_first_at, state.pending_lat, state.pending_lon = t, lat, lon

    if state.pending_count < max(confirm_points, 1):
        return state, None

    at, plat, plon = state.pending_first_at or t, state.pending_lat if state.pending_lat is not None else lat, \
        state.pending_lon if state.pending_lon is not None else lon
    kind = "enter" if target else "exit"
    duration = int((at - state.since).total_seconds()) if kind == "exit" else None
    state.inside, state.since = target, at
    state.pending_inside, state.pending_count, state.pending_first_at = None, 0, None
    state.pending_lat = state.pending_lon = None
    return state, Transition(kind, at, plat, plon, max(duration, 0) if duration is not None else None)


def in_schedule(schedule: dict | None, at_local: datetime) -> bool:
    """schedule = {"days": [0..6] (0=Dushanba), "from": "HH:MM", "to": "HH:MM"}; None = doim.
    `to < from` bo'lsa oraliq yarim tundan o'tadi (masalan 22:00–06:00: kun = boshlanish kuni)."""
    if not schedule:
        return True
    days = schedule.get("days")
    f, to = schedule.get("from", "00:00"), schedule.get("to", "23:59")
    cur = at_local.strftime("%H:%M")
    wd = at_local.weekday()
    if f <= to:
        return (days is None or wd in days) and f <= cur <= to
    if cur >= f:
        return days is None or wd in days
    if cur <= to:
        return days is None or ((wd - 1) % 7) in days
    return False
