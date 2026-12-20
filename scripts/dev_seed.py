"""Faqat DEVELOPMENT: demo ma'lumot (SQLite yoki PostgreSQL). Haqiqiy qurilma/ma'lumot EMAS.

Yaratadi: rollar, "Test tashkilot", 4 ta foydalanuvchi (hammasida bir xil TEST paroli), 3 ta yuk mashinasi (har biriga qurilma va
haydovchi), geozona va bildirishnoma qoidalari. Qurilmalarni scripts/simulate_device.py TAQLID qiladi.
"""
import asyncio

import models  # noqa: F401
from config import settings
from database import Base, SessionLocal, engine
from models import (Device, Driver, DriverAssignment, FuelSensor, Geofence, NotificationRule, Organization, Role, User, Vehicle)
from security.passwords import hash_password

assert settings.app_env == "development", "Faqat development uchun"
PASSWORD = "Dev-Password-123"

TRUCKS = [  # (davlat raqami, nomi, marka, model, IMEI, telefon, haydovchi)
    ("01A777AA", "Isuzu NPR (yuk)", "Isuzu", "NPR", "356938035643809", "+998901112233", ("Valiyev", "Ali")),
    ("01B555BB", "Kamaz 65115 (yuk)", "Kamaz", "65115", "490154203237518", "+998901112244", ("Karimov", "Bobur")),
    ("01C333CC", "Damas (yengil yuk)", "Chevrolet", "Damas", "352099001761481", "+998901112255", ("Rahimov", "Sardor")),
]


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
        h = hash_password(PASSWORD)
        for email, name, role in (("admin@test.uz", "Test Admin", "org_admin"), ("manager@test.uz", "Test Menejer", "manager"),
                                  ("dispatcher@test.uz", "Test Dispetcher", "dispatcher"), ("viewer@test.uz", "Test Kuzatuvchi", "viewer")):
            s.add(User(email=email, password_hash=h, full_name=name, role_code=role, organization_id=org.id))
        s.add(User(email="root@test.uz", password_hash=h, full_name="Test Super Admin", role_code="super_admin", organization_id=None))   # faqat lokal demo
        for plate, name, brand, model, imei, phone, (last, first) in TRUCKS:
            v = Vehicle(organization_id=org.id, plate_number=plate, name=name, brand=brand, model=model, vehicle_type="Yuk mashinasi", year=2021,
                        fuel_type="diesel" if plate != "01C333CC" else "methane", tank_capacity_l=200 if plate != "01A777AA" else 150)
            d = Driver(organization_id=org.id, first_name=first, last_name=last, phone=phone.replace("22", "99"))
            s.add_all([v, d])
            await s.flush()
            # 3-yuk mashinasi: SOS tugmasi IO 4 ga ulangan (config.sos_io); 2- va 3-mashinada yoqilg'i datchigi IO 9 (kalibrovka: 500 mV = 0 l, 4500 mV = 200 l)
            s.add(Device(organization_id=org.id, imei=imei, protocol="teltonika", vehicle_id=v.id, manufacturer="Teltonika",
                         model="FMB920 (simulyator)", config={"sos_io": 4} if plate == "01C333CC" else {}))
            if plate != "01A777AA":
                s.add(FuelSensor(organization_id=org.id, vehicle_id=v.id, source="io_9", tank_capacity_l=200, calibration=[[500, 0], [4500, 200]],
                                 smoothing=5, refuel_min_l=8, drain_min_l=10))
            if plate == "01A777AA":
                d.shift = {"days": [0, 1, 2, 3, 4], "from": "08:00", "to": "18:00"}   # dam olish kuni harakat = smenadan tashqari (demo)
            s.add(DriverAssignment(organization_id=org.id, driver_id=d.id, vehicle_id=v.id))
        # Demo geozona: 1-yuk mashinasi aylanasining shimoliy nuqtasida ("Markaziy ombor")
        s.add(Geofence(organization_id=org.id, name="Markaziy ombor", description="Demo geozona", shape="circle", center_lat=41.3211,
                       center_lon=69.2797, radius_m=300, all_vehicles=True, hysteresis_m=20, confirm_points=2))
        for name, kind, params, chans in (("Tezlik 50 km/soat", "speed_limit", {"speed_limit_kmh": 50, "min_duration_s": 5}, ["web"]),
                                          ("Ombor: kirish", "geofence_enter", {}, ["web"]), ("Ombor: chiqish", "geofence_exit", {}, ["web"]),
                                          ("Aloqa uzildi", "offline", {"offline_minutes": 30}, ["web"]),
                                          ("SOS", "sos", {}, ["web"]), ("GPS signali yo'q", "device_malfunction", {"no_fix_minutes": 15}, ["web"]),
                                          ("Smenadan tashqari", "outside_shift", {}, ["web"]), ("Yoqilg'i quyildi", "fuel_refuel", {"min_liters": 10}, ["web"]),
                                          ("Yoqilg'i kamaydi", "fuel_drain", {"min_liters": 10}, ["web"])):
            s.add(NotificationRule(organization_id=org.id, name=name, kind=kind, params=params, channels=chans,
                                   roles=["org_admin", "manager", "dispatcher"], vehicle_ids=[], cooldown_s=60))
        await s.commit()
    print("seed ok")


asyncio.run(main())
