"""Jonli monitoring: xabar shinasi (Memory/Redis) va holat snapshot'i."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import AsyncIterator, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models import Device, Driver, DriverAssignment, Vehicle
from services.device_status import live_status

log = logging.getLogger(__name__)
MOVING_MIN_SPEED_KMH = 3.0


class LiveBus(Protocol):
    async def publish(self, org_id: str, payload: dict) -> None: ...
    def subscribe(self, org_id: str) -> "AsyncIterator[dict]": ...
    async def close(self) -> None: ...


class MemoryBus:
    """Bitta jarayon ichida (test/dev). Gateway alohida jarayon bo'lgani uchun productionda RedisBus."""

    def __init__(self) -> None:
        self.subs: dict[str, set[asyncio.Queue]] = {}

    async def publish(self, org_id: str, payload: dict) -> None:
        for q in list(self.subs.get(org_id, ())):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                # Sekin obunachi GPS qabul qilishni to'xtatmasin: eng eskisini tashlaymiz (mijoz keyin snapshot oladi)
                try:
                    q.get_nowait()
                    q.put_nowait(payload)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass

    async def subscribe(self, org_id: str) -> AsyncIterator[dict]:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self.subs.setdefault(org_id, set()).add(q)
        try:
            while True:
                yield await q.get()
        finally:
            self.subs[org_id].discard(q)

    async def close(self) -> None:
        self.subs.clear()


class RedisBus:
    def __init__(self, url: str) -> None:
        import redis.asyncio as redis
        self.r = redis.from_url(url)

    async def publish(self, org_id: str, payload: dict) -> None:
        await self.r.publish(f"live:{org_id}", json.dumps(payload))

    async def subscribe(self, org_id: str) -> AsyncIterator[dict]:
        ps = self.r.pubsub()
        await ps.subscribe(f"live:{org_id}")
        try:
            async for m in ps.listen():
                if m["type"] == "message":
                    try:
                        yield json.loads(m["data"])
                    except ValueError:
                        log.warning("live: noto'g'ri JSON")
        finally:
            await ps.unsubscribe(f"live:{org_id}")
            await ps.aclose()

    async def close(self) -> None:
        await self.r.aclose()


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


async def snapshot(session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None) -> list[dict]:
    """Tashkilotning barcha (arxivlanmagan) transportlari va ularning oxirgi holati."""
    now = now or datetime.now(timezone.utc)
    vehicles = (await session.execute(select(Vehicle).where(Vehicle.organization_id == org_id,
                                                            Vehicle.archived_at.is_(None)).order_by(Vehicle.plate_number))).scalars().all()
    devices = {d.vehicle_id: d for d in (await session.execute(select(Device).where(
        Device.organization_id == org_id, Device.vehicle_id.is_not(None), Device.archived_at.is_(None)))).scalars()}
    cur = {a.vehicle_id: a.driver_id for a in (await session.execute(select(DriverAssignment).where(
        DriverAssignment.organization_id == org_id, DriverAssignment.valid_to.is_(None)))).scalars()}
    names = {d.id: f"{d.last_name} {d.first_name}" for d in (await session.execute(
        select(Driver).where(Driver.id.in_(set(cur.values()))))).scalars()} if cur else {}
    out = []
    for v in vehicles:
        d = devices.get(v.id)
        status = live_status(d.last_seen_at if d else None, d.last_gps_time if d else None, now,
                             settings.online_max_minutes, settings.stale_max_minutes)
        speed = d.last_speed_kmh if d else None
        out.append({
            "vehicle_id": str(v.id), "plate_number": v.plate_number, "name": v.name, "brand": v.brand, "model": v.model,
            "driver_name": names.get(cur.get(v.id)), "has_device": d is not None,
            "lat": d.last_lat if d else None, "lon": d.last_lon if d else None,
            "speed_kmh": speed, "heading": d.last_heading if d else None, "ignition": d.last_ignition if d else None,
            "satellites": d.last_satellites if d else None,
            "gps_time": _iso(d.last_gps_time) if d else None, "seen_at": _iso(d.last_seen_at) if d else None,
            "status": status, "moving": status == "online" and (speed or 0) > MOVING_MIN_SPEED_KMH,
        })
    return out
