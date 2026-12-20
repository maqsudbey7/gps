"""Hodisa mexanizmi: GPS nuqtalaridan va davriy tekshiruvlardan hodisalarni aniqlaydi, bildirishnoma yaratadi.

Hodisalar faqat mos yoqilgan qoida bor bo'lsa `events` jadvaliga yoziladi (shovqinni cheklash uchun);
geozona kirish/chiqishlari esa har doim `geofence_events` ga yoziladi.
Detektor holati `Device.event_state` (JSON) da saqlanadi: qayta ishga tushganda ham takror hodisa chiqmaydi.
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from gps_gateway.protocols.base import Position
from models import (Device, DriverAssignment, Driver, Event, Geofence, GeofenceEvent, GeofenceState, GeofenceVehicle, Notification,
                    NotificationDelivery, NotificationRule, User, Vehicle)
from services import delivery
from services.geofence_engine import FenceState, in_schedule, step
from services.geometry import signed_distance_m
from services.notify_kinds import DEFAULT_ROLES
from services.trips import TASHKENT, utc

log = logging.getLogger(__name__)

STILL_KMH = 3.0
SPEED_REARM_KMH = 3.0           # tezlik chegaradan shuncha pasaysagina qayta ishga tushadi (yolg'on takrorlarga qarshi)
HARSH_MAX_DT_S = 3.0
COOLDOWN_KINDS = {"speed_limit", "harsh_braking", "harsh_acceleration", "offline", "long_stop"}


def fmt_local(dt: datetime) -> str:
    return utc(dt).astimezone(TASHKENT).strftime("%d.%m.%Y %H:%M:%S")


@dataclass
class Ctx:
    s: AsyncSession
    org_id: uuid.UUID
    now: datetime
    transports: dict
    rules: list[NotificationRule]
    plates: dict[uuid.UUID, str] = field(default_factory=dict)
    users: list[User] | None = None
    created: int = 0
    shift_cache: dict = field(default_factory=dict)


class EventEngine:
    def __init__(self, session_factory: Callable[[], AsyncSession], transports: dict | None = None,
                 clock: Callable[[], datetime] | None = None, cache_ttl: float = 0.0) -> None:
        """cache_ttl > 0: qoidalar, geozonalar va davlat raqamlari shuncha soniya xotirada saqlanadi (har paketda bazaga bormaslik uchun).
        Qoida/geozona o'zgarishi shu vaqt ichida kechikib kuchga kiradi. 0 = o'chirilgan (testlar)."""
        self.cache_ttl = cache_ttl
        self._cache: dict[tuple, tuple[float, object]] = {}
        self.sf = session_factory
        self.transports = transports if transports is not None else delivery.build_transports()
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    # ---------- umumiy yordamchilar ----------
    async def _ctx(self, s: AsyncSession, org_id: uuid.UUID) -> Ctx:
        async def load():
            return list((await s.execute(select(NotificationRule).where(
                NotificationRule.organization_id == org_id, NotificationRule.enabled.is_(True)))).scalars())
        rules = await self._cached(("rules", org_id), load)
        return Ctx(s, org_id, self.clock(), self.transports, rules)

    async def _cached(self, key: tuple, loader):
        if self.cache_ttl <= 0:
            return await loader()
        now = time.monotonic()
        hit = self._cache.get(key)
        if hit and now - hit[0] < self.cache_ttl:
            return hit[1]
        value = await loader()
        self._cache[key] = (now, value)
        return value

    @staticmethod
    async def _plate(c: Ctx, vehicle_id: uuid.UUID) -> str:
        if vehicle_id not in c.plates:
            v = await c.s.get(Vehicle, vehicle_id)
            c.plates[vehicle_id] = v.plate_number if v else "?"
        return c.plates[vehicle_id]

    @staticmethod
    def _matching(c: Ctx, kind: str, vehicle_id: uuid.UUID, geofence_id: str | None = None) -> list[NotificationRule]:
        out = []
        for r in c.rules:
            if r.kind != kind:
                continue
            if r.vehicle_ids and str(vehicle_id) not in r.vehicle_ids:
                continue
            gids = (r.params or {}).get("geofence_ids")
            if geofence_id is not None and gids and geofence_id not in gids:
                continue
            out.append(r)
        return out

    async def _recipients(self, c: Ctx, roles: list[str]) -> list[User]:
        if c.users is None:
            c.users = list((await c.s.execute(select(User).where(User.organization_id == c.org_id, User.is_active.is_(True)))).scalars())
        return [u for u in c.users if u.role_code in (roles or DEFAULT_ROLES)]

    async def _emit(self, c: Ctx, kind: str, vehicle_id: uuid.UUID, at: datetime, lat: float | None, lon: float | None,
                    title: str, body: str, data: dict | None = None, rules: list[NotificationRule] | None = None,
                    geofence_id: str | None = None) -> None:
        rules = self._matching(c, kind, vehicle_id, geofence_id) if rules is None else rules
        if not rules:
            return
        c.s.add(Event(organization_id=c.org_id, vehicle_id=vehicle_id, kind=kind, at=at, lat=lat, lon=lon, data=data))
        for r in rules:
            await self._notify(c, r, vehicle_id, kind, at, title, body)

    async def _notify(self, c: Ctx, rule: NotificationRule, vehicle_id: uuid.UUID, kind: str, at: datetime, title: str, body: str) -> None:
        if kind in COOLDOWN_KINDS and rule.cooldown_s > 0:
            last = (await c.s.execute(select(Notification.created_at).where(
                Notification.rule_id == rule.id, Notification.vehicle_id == vehicle_id)
                .order_by(Notification.created_at.desc()).limit(1))).scalar_one_or_none()
            if last is not None and (c.now - utc(last)).total_seconds() < rule.cooldown_s:
                return
        for u in await self._recipients(c, rule.roles):
            n = Notification(organization_id=c.org_id, user_id=u.id, rule_id=rule.id, vehicle_id=vehicle_id, kind=kind,
                             title=title[:200], body=body, event_at=at, created_at=c.now)
            c.s.add(n)
            await c.s.flush()
            for ch in dict.fromkeys(rule.channels or ["web"]):
                status, detail = delivery.initial_delivery(ch, u, c.transports)
                c.s.add(NotificationDelivery(organization_id=c.org_id, notification_id=n.id, channel=ch, status=status,
                                             detail=detail, next_attempt_at=None, sent_at=c.now if status == "sent" else None))
            c.created += 1

    # ---------- GPS nuqtalari bo'yicha ----------
    async def _shift(self, c: Ctx, vid: uuid.UUID, at: datetime) -> tuple[dict | None, str]:
        """Transportga hozir biriktirilgan haydovchining ish smenasi (bo'lsa) va ismi."""
        if vid not in c.shift_cache:
            a = (await c.s.execute(select(DriverAssignment).where(DriverAssignment.vehicle_id == vid, DriverAssignment.valid_to.is_(None)))).scalars().first()
            d = await c.s.get(Driver, a.driver_id) if a else None
            c.shift_cache[vid] = (d.shift, f"{d.last_name} {d.first_name}") if d else (None, "")
        return c.shift_cache[vid]

    async def process_alarms(self, org_id: uuid.UUID, vehicle_id: uuid.UUID, device_id: uuid.UUID, positions: list[Position]) -> int:
        """Qurilma signallari (SOS, quvvat uzilishi). Koordinata bo'lmasa oxirgi ma'lum joylashuv ishlatiladi; takror paket takror signal bermaydi."""
        async with self.sf() as s:
            c = await self._ctx(s, org_id)
            dev = await s.get(Device, device_id)
            if dev is None:
                return 0
            plate = await self._plate(c, vehicle_id)
            st = dict(dev.event_state or {})
            seen = list(st.get("alarms", []))
            for p in sorted(positions, key=lambda x: x.gps_time):
                key = f"{p.event_code}|{utc(p.gps_time).isoformat()}"
                if key in seen:
                    continue
                seen.append(key)
                lat, lon = (p.lat, p.lon) if p.has_fix else (dev.last_lat, dev.last_lon)
                await self._alarm(c, vehicle_id, plate, p.event_code, p.gps_time, lat, lon)
            st["alarms"] = seen[-30:]
            dev.event_state = st
            await s.commit()
            return c.created

    async def _alarm(self, c: Ctx, vid: uuid.UUID, plate: str, code: str | None, at: datetime, lat, lon) -> None:
        where = f" Joylashuv: {lat:.5f}, {lon:.5f}" if lat is not None and lon is not None else " Joylashuv noma'lum."
        if code == "sos":
            await self._emit(c, "sos", vid, at, lat, lon, f"{plate}: SOS! favqulodda signal", f"{fmt_local(at)}.{where}", {"source": "device"})
        elif code == "power_cut":
            await self._emit(c, "power_disconnected", vid, at, lat, lon, f"{plate}: tashqi quvvat uzildi", f"{fmt_local(at)}.{where}", {"source": "alarm"})

    async def process_status(self, org_id: uuid.UUID, vehicle_id: uuid.UUID, device_id: uuid.UUID, ignition: bool | None, alarm: str | None) -> int:
        """Holat paketi (heartbeat): kalit o'zgarishi va signal (signal faqat paydo bo'lganda, qaytarilmaydi)."""
        async with self.sf() as s:
            c = await self._ctx(s, org_id)
            dev = await s.get(Device, device_id)
            if dev is None:
                return 0
            plate = await self._plate(c, vehicle_id)
            st = dict(dev.event_state or {})
            now = c.now
            if ignition is not None:
                if st.get("ign") is not None and st["ign"] != ignition:
                    await self._emit(c, "ignition_on" if ignition else "ignition_off", vid := vehicle_id, now, dev.last_lat, dev.last_lon,
                                     f"{plate}: kalit {'yoqildi' if ignition else 'oʻchirildi'}", fmt_local(now))
                st["ign"] = ignition
            if alarm and st.get("status_alarm") != alarm:
                await self._alarm(c, vehicle_id, plate, alarm, now, dev.last_lat, dev.last_lon)
            st["status_alarm"] = alarm
            dev.event_state = st
            await s.commit()
            return c.created

    async def process_points(self, org_id: uuid.UUID, vehicle_id: uuid.UUID, device_id: uuid.UUID, positions: list[Position]) -> int:
        """Yangi (kech bo'lmagan) nuqtalar, vaqt bo'yicha tartiblangan. Yaratilgan bildirishnomalar sonini qaytaradi."""
        if not positions:
            return 0
        positions = sorted(positions, key=lambda p: p.gps_time)
        async with self.sf() as s:
            c = await self._ctx(s, org_id)
            dev = await s.get(Device, device_id)
            if dev is None:
                return 0
            plate = await self._plate(c, vehicle_id)
            st = dict(dev.event_state or {})
            shift_rules = self._matching(c, "outside_shift", vehicle_id)
            shift = await self._shift(c, vehicle_id, positions[-1].gps_time) if shift_rules else (None, "")
            await self._point_detectors(c, vehicle_id, plate, positions, st, (dev.config or {}).get("sos_io"), shift_rules, shift)
            await self._geofences(c, vehicle_id, plate, positions)
            # turib qolish boshlanishi (uzoq to'xtash uchun)
            ss = utc(dev.stationary_since)
            for p in positions:
                if (p.speed_kmh or 0) >= STILL_KMH:
                    ss = None
                elif ss is None:
                    ss = p.gps_time
            dev.stationary_since = ss
            dev.event_state = st
            await s.commit()
            return c.created

    async def _point_detectors(self, c: Ctx, vid: uuid.UUID, plate: str, positions: list[Position], st: dict, sos_io: int | None = None,
                               shift_rules: list | None = None, shift: tuple | None = None) -> None:
        speed_rules = self._matching(c, "speed_limit", vid)
        volt_rules = self._matching(c, "power_disconnected", vid)
        brake_rules = self._matching(c, "harsh_braking", vid)
        accel_rules = self._matching(c, "harsh_acceleration", vid)
        prev = st.get("last")
        for p in positions:
            t = p.gps_time
            # --- kalit ---
            if p.ignition is not None:
                prev_ign = st.get("ign")
                if prev_ign is not None and p.ignition != prev_ign:
                    k = "ignition_on" if p.ignition else "ignition_off"
                    await self._emit(c, k, vid, t, p.lat, p.lon, f"{plate}: kalit {'yoqildi' if p.ignition else 'oʻchirildi'}",
                                     f"{fmt_local(t)}. Joylashuv: {p.lat:.5f}, {p.lon:.5f}")
                st["ign"] = p.ignition
            # --- SOS: Teltonika'da qurilma konfiguratsiyasida ko'rsatilgan IO (config.sos_io) 0 -> 0 dan farqli bo'lganda ---
            if isinstance(sos_io, int) and p.sensors:
                v = p.sensors.get(f"io_{sos_io}")
                if isinstance(v, int):
                    if v and not st.get("sosio"):
                        await self._alarm(c, vid, plate, "sos", t, p.lat, p.lon)
                    st["sosio"] = 1 if v else 0
            # --- tashqi quvvat ---
            volt = p.sensors.get("external_voltage_v") if p.sensors else None
            if volt is not None:
                for r in volt_rules:
                    key = f"volt:{r.id}"
                    low = volt < (r.params or {}).get("min_voltage_v", 9)
                    if low and not st.get(key):
                        await self._emit(c, "power_disconnected", vid, t, p.lat, p.lon, f"{plate}: tashqi quvvat uzildi",
                                         f"Kuchlanish {volt:.1f} V. {fmt_local(t)}", {"voltage_v": volt}, rules=[r])
                    st[key] = low
            # --- tezlik chegarasi ---
            sp = p.speed_kmh
            if sp is not None:
                for r in speed_rules:
                    key = f"speed:{r.id}"
                    cfg = r.params or {}
                    limit, min_dur = cfg.get("speed_limit_kmh", 90), cfg.get("min_duration_s", 10)
                    s_ = st.get(key) or {"since": None, "active": False}
                    if sp > limit:
                        since = datetime.fromisoformat(s_["since"]) if s_["since"] else t
                        if (t - utc(since)).total_seconds() >= min_dur and not s_["active"]:
                            await self._emit(c, "speed_limit", vid, t, p.lat, p.lon, f"{plate}: tezlik oshdi",
                                             f"{sp:.0f} km/soat (chegara {limit}). {fmt_local(t)}. Joylashuv: {p.lat:.5f}, {p.lon:.5f}",
                                             {"speed_kmh": sp, "limit_kmh": limit}, rules=[r])
                            s_["active"] = True
                        s_["since"] = utc(since).isoformat()
                    elif sp <= limit - SPEED_REARM_KMH:
                        s_ = {"since": None, "active": False}
                    st[key] = s_
                # --- smenadan tashqari harakat: biriktirilgan haydovchi smenasidan tashqarida harakat boshlandi ---
                if shift_rules and shift and shift[0]:
                    local = utc(t).astimezone(TASHKENT).replace(tzinfo=None)
                    for r in shift_rules:
                        key = f"shift:{r.id}"
                        s_ = st.get(key) or {"flag": False, "still": None}
                        if sp >= STILL_KMH:
                            s_["still"] = None
                            if in_schedule(shift[0], local):
                                s_["flag"] = False
                            elif not s_["flag"]:
                                sh = shift[0]
                                await self._emit(c, "outside_shift", vid, t, p.lat, p.lon, f"{plate}: smenadan tashqari harakat",
                                                 f"Haydovchi {shift[1]} smenasi {sh.get('from')}–{sh.get('to')}. Harakat: {fmt_local(t)}. Joylashuv: {p.lat:.5f}, {p.lon:.5f}",
                                                 {"driver": shift[1]}, rules=[r])
                                s_["flag"] = True
                        elif s_["still"] is None:
                            s_["still"] = utc(t).isoformat()
                        elif (t - datetime.fromisoformat(s_["still"])).total_seconds() >= 300:
                            s_["flag"] = False            # 5 daqiqa turgan: keyingi harakat yangi hodisa
                        st[key] = s_
                # --- keskin tormozlash / tezlanish (GPS tezligidan) ---
                if prev and prev.get("speed") is not None:
                    dt = (t - datetime.fromisoformat(prev["t"])).total_seconds()
                    if 0 < dt <= HARSH_MAX_DT_S:
                        acc = (sp - prev["speed"]) / dt
                        for rules, kind, sign, label in ((brake_rules, "harsh_braking", -1, "keskin tormozlash"),
                                                         (accel_rules, "harsh_acceleration", 1, "keskin tezlanish")):
                            for r in rules:
                                thr = (r.params or {}).get("threshold_kmh_per_s", 10)
                                if sign * acc >= thr:
                                    await self._emit(c, kind, vid, t, p.lat, p.lon, f"{plate}: {label}",
                                                     f"{abs(acc):.1f} km/soat/s ({prev['speed']:.0f} → {sp:.0f} km/soat). {fmt_local(t)}",
                                                     {"accel_kmh_per_s": acc}, rules=[r])
            prev = {"t": utc(t).isoformat(), "speed": sp}
        st["last"] = prev

    async def _geofences(self, c: Ctx, vid: uuid.UUID, plate: str, positions: list[Position]) -> None:
        s = c.s
        async def load_fences():
            return list((await s.execute(select(Geofence).where(
                Geofence.organization_id == c.org_id, Geofence.active.is_(True), Geofence.archived_at.is_(None)))).scalars())
        fences = await self._cached(("fences", c.org_id), load_fences)
        if not fences:
            return
        assigned = set((await s.execute(select(GeofenceVehicle.geofence_id).where(GeofenceVehicle.vehicle_id == vid))).scalars())
        for f in fences:
            if not (f.all_vehicles or f.id in assigned):
                continue
            row = await s.get(GeofenceState, (f.id, vid))
            state = None if row is None else FenceState(
                inside=row.inside, since=utc(row.since), pending_inside=row.pending_inside, pending_count=row.pending_count or 0,
                pending_first_at=utc(row.pending_first_at), pending_lat=row.pending_lat, pending_lon=row.pending_lon,
                last_point_at=utc(row.last_point_at))
            for p in positions:
                signed = signed_distance_m(f.shape, p.lat, p.lon, center=(f.center_lat, f.center_lon) if f.shape == "circle" else None,
                                           radius_m=f.radius_m, polygon=f.polygon)
                state, tr = step(state, p.gps_time, p.lat, p.lon, signed, f.hysteresis_m, f.confirm_points)
                if tr:
                    sched = in_schedule(f.schedule, tr.at.astimezone(TASHKENT).replace(tzinfo=None))
                    s.add(GeofenceEvent(organization_id=c.org_id, geofence_id=f.id, vehicle_id=vid, kind=tr.kind, at=tr.at,
                                        lat=tr.lat, lon=tr.lon, duration_s=tr.duration_s, in_schedule=sched))
                    if sched:
                        enter = tr.kind == "enter"
                        extra = "" if enter or tr.duration_s is None else f" Zonada {tr.duration_s // 60} daq {tr.duration_s % 60} s bo'ldi."
                        await self._emit(c, f"geofence_{tr.kind}", vid, tr.at, tr.lat, tr.lon,
                                         f"{plate}: «{f.name}» zonasiga kirdi" if enter else f"{plate}: «{f.name}» zonasidan chiqdi",
                                         f"{fmt_local(tr.at)}.{extra} Joylashuv: {tr.lat:.5f}, {tr.lon:.5f}",
                                         {"geofence_id": str(f.id), "geofence": f.name, "duration_s": tr.duration_s},
                                         geofence_id=str(f.id))
            if state is not None:
                if row is None:
                    row = GeofenceState(geofence_id=f.id, vehicle_id=vid, organization_id=c.org_id, inside=state.inside, since=state.since)
                    s.add(row)
                row.inside, row.since = state.inside, state.since
                row.pending_inside, row.pending_count = state.pending_inside, state.pending_count
                row.pending_first_at, row.pending_lat, row.pending_lon = state.pending_first_at, state.pending_lat, state.pending_lon
                row.last_point_at = state.last_point_at

    async def _fuel_checks(self, c: Ctx, d: Device, st: dict, plate: str) -> int:
        """Oxirgi 3 soatdagi quyish/kamayish hodisalari (kalibrovka bor transport uchun); har hodisa bir marta."""
        rules = self._matching(c, "fuel_refuel", d.vehicle_id) + self._matching(c, "fuel_drain", d.vehicle_id)
        over_rules = self._matching(c, "fuel_overuse", d.vehicle_id)
        if not rules and not over_rules:
            return 0
        from models import FuelSensor
        from services import fuel as fuelsvc
        sensor = (await c.s.execute(select(FuelSensor).where(FuelSensor.vehicle_id == d.vehicle_id))).scalar_one_or_none()
        if sensor is None or len(sensor.calibration or []) < 2:
            return 0
        a = await fuelsvc.vehicle_analysis(c.s, sensor, c.now - timedelta(hours=3), c.now)
        seen, n = list(st.get("fuel_seen", [])), 0
        for e in a["events"]:
            key = f"{e.kind}|{e.start.isoformat()}"
            if key in seen or e.end > c.now:
                continue
            kind = "fuel_refuel" if e.kind == "refuel" else "fuel_drain"
            matching = [r for r in rules if r.kind == kind and e.liters >= (r.params or {}).get("min_liters", 10)]
            seen.append(key)
            if not matching:
                continue
            title = f"{plate}: yoqilg'i quyildi (+{e.liters:.0f} l)" if e.kind == "refuel" else f"{plate}: yoqilg'i keskin kamaydi (−{e.liters:.0f} l)"
            body = (f"{fmt_local(e.start)}–{fmt_local(e.end)}: {e.before:.0f} l → {e.after:.0f} l. " +
                    ("" if e.kind == "refuel" else "Transport turgan paytda kamaydi: oqish yoki o'g'irlik bo'lishi mumkin, tekshiring."))
            await self._emit(c, kind, d.vehicle_id, e.start, d.last_lat, d.last_lon, title, body,
                             {"liters": round(e.liters, 1), "before": round(e.before, 1), "after": round(e.after, 1)}, rules=matching)
            n += 1
        for r in over_rules:                                     # me'yordan ortiq sarf (harakat paytida ham yoqilg'i ketishi)
            if sensor.norm_l_per_100km is None:
                continue
            dist = await fuelsvc.distance_between(c.s, d.vehicle_id, c.now - timedelta(hours=3), c.now)
            res = fuelsvc.overuse(fuelsvc.summarize(a["points"], a["events"], dist) if a["calibrated"] else None,
                                  sensor.norm_l_per_100km, sensor.overuse_pct, (r.params or {}).get("min_km", 10))
            key = f"overuse|{c.now.date().isoformat()}|{c.now.hour // 3}"
            if res and key not in seen:
                seen.append(key)
                title = f"{plate}: yoqilg'i me'yordan {res['over_pct']:.0f}% ortiq sarflandi"
                body = (f"Oxirgi 3 soatda {res['distance_km']:.0f} km yurdi, {res['consumed_l']:.0f} l sarfladi ({res['actual_l100']:.0f} l/100 km). "
                        f"Me'yor {res['norm_l100']:.0f} l/100 km bo'yicha ~{res['expected_l']:.0f} l bo'lishi kerak edi (ortiqcha ~{res['extra_l']:.0f} l). "
                        "Sabab: yo'l/yuk/haydash uslubi yoki oqish/o'g'irlik bo'lishi mumkin, tekshiring.")
                await self._emit(c, "fuel_overuse", d.vehicle_id, c.now, d.last_lat, d.last_lon, title, body,
                                 {k: round(v, 1) for k, v in res.items()}, rules=[r])
                n += 1
        st["fuel_seen"] = seen[-30:]
        return n

    # ---------- davriy tekshiruvlar (offline, uzoq to'xtash) ----------
    async def run_monitor(self) -> dict[str, int]:
        stats = {"offline": 0, "long_stop": 0, "device_malfunction": 0, "fuel": 0}
        async with self.sf() as s:
            orgs = set((await s.execute(select(NotificationRule.organization_id).where(
                NotificationRule.enabled.is_(True), NotificationRule.kind.in_(["offline", "long_stop", "device_malfunction", "fuel_refuel", "fuel_drain", "fuel_overuse"])))).scalars())
        for org_id in orgs:
            async with self.sf() as s:
                c = await self._ctx(s, org_id)
                devices = (await s.execute(select(Device).where(
                    Device.organization_id == org_id, Device.vehicle_id.is_not(None), Device.archived_at.is_(None)))).scalars().all()
                for d in devices:
                    st = dict(d.event_state or {})
                    seen = utc(d.last_seen_at)
                    plate = await self._plate(c, d.vehicle_id)
                    for r in self._matching(c, "offline", d.vehicle_id):
                        key = f"offline:{r.id}"
                        minutes = (r.params or {}).get("offline_minutes", 30)
                        if seen is None:
                            continue   # hech qachon ulanmagan qurilma "uzildi" emas
                        is_off = (c.now - seen) >= timedelta(minutes=minutes)
                        if is_off and not st.get(key):
                            await self._emit(c, "offline", d.vehicle_id, c.now, d.last_lat, d.last_lon, f"{plate}: GPS aloqasi uzildi",
                                             f"Oxirgi ma'lumot: {fmt_local(seen)} ({int((c.now - seen).total_seconds() // 60)} daqiqa oldin)",
                                             {"last_seen_at": seen.isoformat()}, rules=[r])
                            stats["offline"] += 1
                        st[key] = is_off
                    stats["fuel"] += await self._fuel_checks(c, d, st, plate)
                    for r in self._matching(c, "device_malfunction", d.vehicle_id):
                        key = f"mal:{r.id}"
                        minutes = (r.params or {}).get("no_fix_minutes", 15)
                        gps = utc(d.last_gps_time)
                        # aloqada (so'nggi ma'lumot yangi), lekin koordinata uzoq vaqtdan beri yo'q: GPS antenna/signal nosozligi
                        online = seen is not None and (c.now - seen) <= timedelta(minutes=settings.online_max_minutes)
                        bad = online and (gps is None or (c.now - gps) >= timedelta(minutes=minutes))
                        if bad and not st.get(key):
                            ago = "hech qachon koordinata kelmagan" if gps is None else f"oxirgi koordinata {int((c.now - gps).total_seconds() // 60)} daqiqa oldin"
                            await self._emit(c, "device_malfunction", d.vehicle_id, c.now, d.last_lat, d.last_lon,
                                             f"{plate}: GPS signali yo'q (qurilma aloqada)", f"Qurilma ma'lumot yuboryapti, lekin {ago} ({fmt_local(c.now)}). "
                                             f"GPS antennasi yoki ochiq osmon tekshirilsin.", {"last_gps_time": gps.isoformat() if gps else None}, rules=[r])
                            stats["device_malfunction"] += 1
                        st[key] = bool(bad)
                    for r in self._matching(c, "long_stop", d.vehicle_id):
                        key = f"stop:{r.id}"
                        minutes = (r.params or {}).get("long_stop_minutes", 30)
                        ss = utc(d.stationary_since)
                        online = seen is not None and (c.now - seen) <= timedelta(minutes=settings.stale_max_minutes)
                        if ss and online and (c.now - ss) >= timedelta(minutes=minutes) and st.get(key) != ss.isoformat():
                            await self._emit(c, "long_stop", d.vehicle_id, c.now, d.last_lat, d.last_lon, f"{plate}: uzoq to'xtash",
                                             f"{int((c.now - ss).total_seconds() // 60)} daqiqadan beri turibdi ({fmt_local(ss)} dan). "
                                             f"Joylashuv: {d.last_lat}, {d.last_lon}", {"since": ss.isoformat()}, rules=[r])
                            st[key] = ss.isoformat()
                            stats["long_stop"] += 1
                    d.event_state = st
                await s.commit()
        return stats
