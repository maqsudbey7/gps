"""Qabul pipeline'i: autentifikatsiya -> validatsiya -> dublikat/kech paket -> saqlash -> publish.

Qoidalar:
  * Faqat ro'yxatdagi (arxivlanmagan, faol) qurilma qabul qilinadi; protokol mos kelishi shart.
  * ACK: bazaga muvaffaqiyatli ishlov berilgan yozuvlar soni (saqlangan, dublikat yoki yaroqsiz deb rad
    etilgan). Baza xatosida 0 qaytadi, qurilma bufer'dan qayta yuboradi.
  * Dublikat = (device_id, gps_time) mavjud. Kech paket (oxirgi koordinatadan eski) saqlanadi, lekin
    "oxirgi joylashuv"ni orqaga qaytarmaydi.
  * Koordinatasiz (no fix) yozuvlar gps_points'ga YOZILMAYDI.
"""
from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from gps_gateway.protocols.base import ALARM_CODES, Position
from models import Device, GpsPoint, RawPacket, Organization

log = logging.getLogger(__name__)

MAX_SPEED_KMH = 400.0
JUMP_SPEED_KMH = 350.0
FUTURE_TOLERANCE = timedelta(minutes=5)
MIN_VALID_TIME = datetime(2015, 1, 1, tzinfo=timezone.utc)


class Publisher(Protocol):
    async def publish(self, org_id: str, payload: dict) -> None: ...


@dataclass
class DeviceInfo:
    id: object
    org_id: object
    imei: str
    protocol: str | None


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def validate(p: Position, now: datetime) -> str | None:
    """None = yaroqli, aks holda rad etish sababi."""
    if not p.has_fix:
        return "no_fix"
    for v in (p.lat, p.lon):
        if v is None or math.isnan(v) or math.isinf(v):
            return "bad_coordinates"
    if not (-90 <= p.lat <= 90 and -180 <= p.lon <= 180):
        return "bad_coordinates"
    if p.gps_time > now + FUTURE_TOLERANCE:
        return "future_time"
    if p.gps_time < MIN_VALID_TIME:
        return "bad_time"
    if p.speed_kmh is not None and not (0 <= p.speed_kmh <= MAX_SPEED_KMH):
        return "bad_speed"
    return None


class IngestService:
    def __init__(self, session_factory: Callable[[], AsyncSession], publisher: Publisher | None = None,
                 clock: Callable[[], datetime] | None = None, raw_log: str | None = None, events=None, buffered_log: bool = False) -> None:
        self.buffered_log = buffered_log   # True: paket logi navbat orqali guruhlab yoziladi (ACK logni kutmaydi)
        self._log_q: asyncio.Queue | None = None
        self._log_task: asyncio.Task | None = None
        self.sf = session_factory
        self.events = events   # services.events.EventEngine (ixtiyoriy)
        self.publisher = publisher
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.raw_log = raw_log or settings.raw_packet_log

    # --- autentifikatsiya ---
    async def authenticate(self, imei: str, adapter_name: str) -> tuple[DeviceInfo | None, str]:
        async with self.sf() as s:
            d = (await s.execute(select(Device).where(Device.imei == imei))).scalar_one_or_none()
        if d is None:
            return None, "unknown_device"
        if d.archived_at is not None or d.status != "active":
            return None, "device_disabled"
        async with self.sf() as s2:
            org = await s2.get(Organization, d.organization_id)
        if org is None or org.status != "active":
            return None, "org_blocked"
        if d.protocol and d.protocol != adapter_name:
            return None, "protocol_mismatch"
        return DeviceInfo(d.id, d.organization_id, d.imei, d.protocol), "ok"

    # --- paket logi ---
    async def log_packet(self, imei: str | None, protocol: str, remote: str | None, raw: bytes, result: str) -> None:
        if self.raw_log != "all" and result == "ok":
            return
        if self.buffered_log:
            if self._log_q is None:
                self._log_q = asyncio.Queue(maxsize=5000)
                self._log_task = asyncio.create_task(self._log_writer())
            try:
                self._log_q.put_nowait(RawPacket(imei=imei, protocol=protocol, remote_addr=remote, payload_hex=raw.hex()[:4096], result=result))
            except asyncio.QueueFull:
                log.warning("raw packet log navbati to'ldi, paket logi tashlandi")
            return
        try:
            async with self.sf() as s:
                s.add(RawPacket(imei=imei, protocol=protocol, remote_addr=remote, payload_hex=raw.hex()[:4096], result=result))
                await s.commit()
        except Exception:  # log yozilmasa ham asosiy oqim to'xtamasin
            log.exception("raw packet log yozilmadi")

    async def _log_writer(self) -> None:
        """Navbatdagi paket loglarini bitta tranzaksiyada guruhlab yozadi (har paketga alohida commit o'rniga)."""
        assert self._log_q is not None
        while True:
            batch = [await self._log_q.get()]
            await asyncio.sleep(0.2)
            while not self._log_q.empty() and len(batch) < 200:
                batch.append(self._log_q.get_nowait())
            try:
                async with self.sf() as s:
                    s.add_all(batch)
                    await s.commit()
            except Exception:  # log yozilmasa ham asosiy oqim to'xtamasin
                log.exception("raw packet log yozilmadi (%d ta)", len(batch))

    async def flush_logs(self) -> None:
        """Navbatni bo'shatguncha kutadi (to'xtatishdan oldin / testlarda)."""
        while self._log_q is not None and not self._log_q.empty():
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)

    # --- heartbeat ---
    async def touch(self, dev: DeviceInfo, ignition: bool | None = None, alarm: str | None = None) -> None:
        """Heartbeat/holat paketi: aloqa vaqti, (bo'lsa) kalit holati va signal."""
        veh_id = None
        async with self.sf() as s:
            d = await s.get(Device, dev.id)
            if d:
                d.last_seen_at = self.clock()
                if ignition is not None:
                    d.last_ignition = ignition
                veh_id = d.vehicle_id
                await s.commit()
        if self.events and veh_id and (ignition is not None or alarm):
            try:
                await self.events.process_status(dev.org_id, veh_id, dev.id, ignition, alarm)
            except Exception:
                log.exception("holat hodisalari xatosi")

    # --- asosiy yo'l ---
    async def handle_positions(self, dev: DeviceInfo, positions: list[Position]) -> tuple[int, str]:
        """(ack soni, natija yorlig'i). Istisno chiqmaydi: baza xatosida (0, 'db_error')."""
        try:
            return await self._handle(dev, positions)
        except Exception:
            log.exception("ingest xatosi imei=%s", dev.imei)
            return 0, "db_error"

    async def _handle(self, dev: DeviceInfo, positions: list[Position]) -> tuple[int, str]:
        now = self.clock()
        valid: dict[datetime, Position] = {}
        n_valid = 0
        for p in positions:
            if validate(p, now) is None:
                n_valid += 1
                valid.setdefault(p.gps_time, p)  # paket ichidagi takrorlar
        batch_dups = n_valid - len(valid)

        stored: list[Position] = []
        db_dups = 0
        publish_payload = None
        async with self.sf() as s:
            d = await s.get(Device, dev.id)
            if d is None:
                raise RuntimeError("qurilma o'chirilgan")
            times = list(valid)
            existing = set()
            if times:
                rows = (await s.execute(select(GpsPoint.gps_time).where(GpsPoint.device_id == dev.id,
                                                                       GpsPoint.gps_time.in_(times)))).scalars().all()
                existing = {_utc(t) for t in rows}
            new = sorted((p for t, p in valid.items() if t not in existing), key=lambda p: p.gps_time)
            db_dups = len(valid) - len(new)

            last_time, last_lat, last_lon = _utc(d.last_gps_time), d.last_lat, d.last_lon
            prev = (last_time, last_lat, last_lon) if last_time else None
            rows_to_add: list[GpsPoint] = []
            for p in new:
                sensors = dict(p.sensors)
                if prev and prev[1] is not None:
                    dt_h = (p.gps_time - prev[0]).total_seconds() / 3600
                    dist = haversine_km(prev[1], prev[2], p.lat, p.lon)
                    if dt_h > 0 and dist / dt_h > JUMP_SPEED_KMH and dist > 0.5:
                        sensors["suspect_jump"] = True
                late = last_time is not None and p.gps_time < last_time
                if late:
                    sensors["late"] = True
                rows_to_add.append(GpsPoint(device_id=dev.id, gps_time=p.gps_time, organization_id=dev.org_id,
                                            vehicle_id=d.vehicle_id, received_at=now, lat=p.lat, lon=p.lon,
                                            speed_kmh=p.speed_kmh, heading=p.heading, altitude=p.altitude,
                                            satellites=p.satellites, ignition=p.ignition, battery=p.battery,
                                            sensors=sensors, event_code=p.event_code))
                if not late:
                    prev = (p.gps_time, p.lat, p.lon)
                    last_time = p.gps_time
                stored.append(p)

            try:
                s.add_all(rows_to_add)
                await s.flush()
            except IntegrityError:  # poyga: parallel ulanish bir vaqtda yozgan
                await s.rollback()
                d = await s.get(Device, dev.id)
                stored, rows_to_add, extra = await self._insert_individually(s, dev, d, new, now)
                db_dups += extra

            veh_id = d.vehicle_id
            d.last_seen_at = now
            newest = max((p for p in stored), key=lambda p: p.gps_time, default=None)
            cur = _utc(d.last_gps_time)
            if newest and (cur is None or newest.gps_time > cur):
                d.last_gps_time, d.last_lat, d.last_lon = newest.gps_time, newest.lat, newest.lon
                d.last_speed_kmh, d.last_heading = newest.speed_kmh, newest.heading
                d.last_ignition, d.last_satellites = newest.ignition, newest.satellites
                publish_payload = {"device_id": str(dev.id), "vehicle_id": str(d.vehicle_id) if d.vehicle_id else None,
                                   "lat": newest.lat, "lon": newest.lon, "speed_kmh": newest.speed_kmh,
                                   "heading": newest.heading, "ignition": newest.ignition,
                                   "satellites": newest.satellites, "gps_time": newest.gps_time.isoformat(),
                                   "seen_at": now.isoformat()}
            await s.commit()

        if publish_payload and self.publisher:
            try:
                await self.publisher.publish(str(dev.org_id), publish_payload)
            except Exception:  # publish xatosi qabulni buzmasin
                log.exception("publish xatosi")

        if self.events and veh_id:
            try:
                if stored:
                    fresh = [p for p in stored if not _is_late(p, rows_to_add)]
                    await self.events.process_points(dev.org_id, veh_id, dev.id, fresh)
                # Signal (SOS, quvvat uzilishi) koordinatasiz bo'lsa ham qayta ishlanadi: saqlanmagan nuqtalar ham hisobga olinadi
                alarms = [p for p in positions if p.event_code in ALARM_CODES]
                if alarms:
                    await self.events.process_alarms(dev.org_id, veh_id, dev.id, alarms)
            except Exception:  # hodisa xatosi qabulni buzmasin
                log.exception("hodisa mexanizmi xatosi")

        dups = db_dups + batch_dups
        if stored:
            result = "late" if all(_is_late(p, rows_to_add) for p in stored) else "ok"
        elif dups:
            result = "duplicate"
        else:
            result = "invalid_data"
        return len(positions), result


    async def _insert_individually(self, s: AsyncSession, dev: DeviceInfo, d: Device, new: list[Position],
                                   now: datetime) -> tuple[list[Position], list[GpsPoint], int]:
        """Zaxira yo'l: har bir nuqta alohida savepoint'da; dublikat bo'lsa o'tkazib yuboriladi."""
        stored: list[Position] = []
        rows: list[GpsPoint] = []
        dups = 0
        for p in new:
            try:
                async with s.begin_nested():
                    row = GpsPoint(device_id=dev.id, gps_time=p.gps_time, organization_id=dev.org_id,
                                   vehicle_id=d.vehicle_id, received_at=now, lat=p.lat, lon=p.lon,
                                   speed_kmh=p.speed_kmh, heading=p.heading, altitude=p.altitude,
                                   satellites=p.satellites, ignition=p.ignition, battery=p.battery,
                                   sensors=p.sensors, event_code=p.event_code)
                    s.add(row)
                    await s.flush()
                stored.append(p)
                rows.append(row)
            except IntegrityError:
                dups += 1
        return stored, rows, dups


def _is_late(p: Position, rows: list[GpsPoint]) -> bool:
    for r in rows:
        if _utc(r.gps_time) == p.gps_time:
            return bool((r.sensors or {}).get("late"))
    return False
