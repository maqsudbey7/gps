"""Faqat DEVELOPMENT: demo transport uchun bugungi sintetik GPS tarixi (3 safar, to'xtashlar, 1 ta uzilish).
Haqiqiy qurilma ma'lumoti EMAS. Ishlatish: python scripts/dev_seed_history.py (avval dev_seed.py)."""
import asyncio
import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

import models  # noqa: F401
from config import settings
from database import SessionLocal
from models import Device, GpsPoint
from services.trips import TASHKENT

assert settings.app_env == "development", "Faqat development uchun"


def route(start: datetime):
    """(vaqt, lat, lon, tezlik, kalit) — Toshkent markazi atrofida."""
    lat, lon, t, out = 41.2995, 69.2401, start, []

    def park(min_, ign=False):
        nonlocal t
        for _ in range(int(min_ * 6)):
            out.append((t, lat, lon, 0.0, ign))
            t += timedelta(seconds=10)

    def drive(min_, kmh, bearing):
        nonlocal t, lat, lon
        for _ in range(int(min_ * 6)):
            d = kmh / 3.6 * 10
            lat += d * math.cos(math.radians(bearing)) / 111_195
            lon += d * math.sin(math.radians(bearing)) / (111_195 * math.cos(math.radians(lat)))
            out.append((t, lat, lon, kmh + 5 * math.sin(t.minute), True))
            t += timedelta(seconds=10)

    park(20)
    drive(12, 42, 60); drive(6, 55, 20); drive(4, 30, 120)
    park(3, ign=True)               # svetofor/qisqa to'xtash: safar ichida qoladi
    drive(5, 48, 160)
    park(35)                        # uzoq to'xtash
    drive(10, 38, 280); drive(8, 50, 200)
    park(25, ign=True)              # dvigatel ishlab turgan to'xtash
    t += timedelta(minutes=45)      # aloqa uzilishi
    drive(9, 45, 90)
    park(10)
    return out


async def main():
    now = datetime.now(timezone.utc)
    local = now.astimezone(TASHKENT)
    start = (local.replace(hour=6, minute=30, second=0, microsecond=0)).astimezone(timezone.utc)
    if start > now - timedelta(hours=4):   # kun hali erta bo'lsa: kechagi kunga
        start -= timedelta(days=1)
    async with SessionLocal() as s:
        dev = (await s.execute(select(Device).where(Device.imei == "356938035643809"))).scalar_one()
        rows = route(start)
        n = 0
        for t, lat, lon, spd, ign in rows:
            s.add(GpsPoint(device_id=dev.id, gps_time=t, organization_id=dev.organization_id, vehicle_id=dev.vehicle_id,
                           received_at=t + timedelta(seconds=1), lat=lat, lon=lon, speed_kmh=spd, ignition=ign, satellites=10))
            n += 1
        await s.commit()
    print(f"{n} nuqta yozildi; sana: {start.astimezone(TASHKENT).date()}")


asyncio.run(main())
