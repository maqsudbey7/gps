"""Faqat DEVELOPMENT: jadvallar, rollar, test tashkilot va foydalanuvchi yaratadi (SQLite yoki PostgreSQL)."""
import asyncio

import models  # noqa: F401
from config import settings
from database import Base, SessionLocal, engine
from models import Device, Organization, Role, User, Vehicle
from security.passwords import hash_password

assert settings.app_env == "development", "Faqat development uchun"


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as s:
        for code in ("super_admin", "org_admin", "manager", "dispatcher", "viewer"):
            if not await s.get(Role, code):
                s.add(Role(code=code, name=code))
        org = Organization(name="Test tashkilot")
        s.add(org)
        await s.flush()
        s.add(User(email="admin@test.uz", password_hash=hash_password("Dev-Password-123"),
                   full_name="Test Admin", role_code="org_admin", organization_id=org.id))
        v = Vehicle(organization_id=org.id, plate_number="01A777AA", name="Demo Isuzu", brand="Isuzu")
        s.add(v)
        await s.flush()
        # Simulyator (scripts/simulate_device.py) shu IMEI bilan ulanadi
        s.add(Device(organization_id=org.id, imei="356938035643809", protocol="teltonika", vehicle_id=v.id,
                     manufacturer="Teltonika", model="FMB920 (simulyator)"))
        await s.commit()
    print("seed ok")


asyncio.run(main())
