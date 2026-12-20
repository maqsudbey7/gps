"""PostgreSQL'ga xos xatti-harakatlar: migratsiya, RLS, partitsiyalar, audit trigger, ingest. Tushuntirish: tests/pg/conftest.py."""
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from database import set_tenant
from gps_gateway.ingest import IngestService
from gps_gateway.protocols.base import Position
from models import AuditLog, Device, GpsPoint, Organization, Vehicle
from services import retention

pytestmark = pytest.mark.pg  # conftest.py: TEST_DATABASE_URL bo'lmasa o'tkazib yuboriladi


async def make_org(owner_factory, name=None) -> uuid.UUID:
    async with owner_factory() as s:
        o = Organization(name=name or f"Org {uuid.uuid4().hex[:6]}")
        s.add(o)
        await s.commit()
        return o.id


async def test_migration_creates_tables_rls_partitions_and_roles(factories):
    _, _, owner = factories
    async with owner() as s:
        n_rls = (await s.execute(text("SELECT count(*) FROM pg_class WHERE relname = ANY(:t) AND relrowsecurity AND relforcerowsecurity"),
                                 {"t": ["vehicles", "devices", "gps_points", "fuel_sensors", "trips"]})).scalar()
        assert n_rls == 5
        parts = set((await s.execute(text("SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid=i.inhrelid JOIN pg_class p ON p.oid=i.inhparent WHERE p.relname='gps_points'"))).scalars())
        assert "gps_points_default" in parts and f"gps_points_{date.today():%Y_%m}" in parts
        assert (await s.execute(text("SELECT count(*) FROM roles"))).scalar() == 5


async def test_tenant_isolation_read_write_and_with_check(factories):
    api, _, owner = factories
    a, b = await make_org(owner), await make_org(owner)
    async with api() as s:
        await set_tenant(s, a)
        s.add(Vehicle(organization_id=a, plate_number="A-1"))
        await s.commit()
    async with api() as s:
        await set_tenant(s, b)
        s.add(Vehicle(organization_id=b, plate_number="B-1"))
        await s.commit()
    async with api() as s:
        await set_tenant(s, a)
        assert [v.plate_number for v in (await s.execute(select(Vehicle))).scalars()] == ["A-1"]
    async with api() as s:
        assert (await s.execute(select(func.count()).select_from(Vehicle))).scalar() == 0          # tenantsiz sessiya hech narsa ko'rmaydi
    async with api() as s:
        await set_tenant(s, a)
        s.add(Vehicle(organization_id=b, plate_number="HACK"))                                      # boshqa tashkilot nomidan yozish
        with pytest.raises((DBAPIError, IntegrityError)):
            await s.commit()


async def test_tenant_context_survives_commit_in_same_session(factories):
    api, _, owner = factories
    a, b = await make_org(owner), await make_org(owner)
    async with owner() as s:
        s.add_all([Vehicle(organization_id=a, plate_number="SC-A"), Vehicle(organization_id=b, plate_number="SC-B")])
        await s.commit()
    async with api() as s:
        await set_tenant(s, a)
        s.add(Vehicle(organization_id=a, plate_number="SC-A2"))
        await s.commit()                                                                              # tranzaksiya tugadi
        plates = sorted(v.plate_number for v in (await s.execute(select(Vehicle))).scalars())        # yangi tranzaksiya: tenant saqlanishi shart
        assert plates == ["SC-A", "SC-A2"]


async def test_bypass_session_sees_all_tenants(factories):
    api, service, owner = factories
    a, b = await make_org(owner), await make_org(owner)
    async with owner() as s:
        s.add_all([Vehicle(organization_id=a, plate_number="BY-A"), Vehicle(organization_id=b, plate_number="BY-B")])
        await s.commit()
    async with service() as s:
        plates = {v.plate_number for v in (await s.execute(select(Vehicle))).scalars()}
        assert {"BY-A", "BY-B"} <= plates


async def test_gateway_ingest_works_with_service_session_and_is_blind_without_it(factories):
    api, service, owner = factories
    org = await make_org(owner)
    imei = "35" + uuid.uuid4().int.__str__()[:13]
    async with owner() as s:
        s.add(Device(organization_id=org, imei=imei, protocol="teltonika"))
        await s.commit()
    t = datetime.now(timezone.utc) - timedelta(minutes=1)
    # S1 muammosining isboti: tenantsiz (API) sessiya bilan gateway qurilmani ko'rmaydi
    blind = IngestService(api)
    assert (await blind.authenticate(imei, "teltonika"))[0] is None
    ok = IngestService(service)
    info, why = await ok.authenticate(imei, "teltonika")
    assert info is not None and why == "ok"
    ack, result = await ok.handle_positions(info, [Position(gps_time=t, lat=41.3, lon=69.2, speed_kmh=30.0, satellites=9)])
    assert (ack, result) == (1, "ok")
    async with owner() as s:
        row = (await s.execute(text("SELECT tableoid::regclass::text, organization_id FROM gps_points WHERE device_id = :d"), {"d": info.id})).one()
        assert row[0].startswith("gps_points_") and row[1] == org
    ack2, res2 = await ok.handle_positions(info, [Position(gps_time=t, lat=41.3, lon=69.2, speed_kmh=30.0, satellites=9)])
    assert res2 == "duplicate"                                                                          # takror nuqta PostgreSQL'da ham rad etiladi


async def test_duplicate_point_primary_key_violation(factories):
    _, _, owner = factories
    org = await make_org(owner)
    async with owner() as s:
        d = Device(organization_id=org, imei="9" * 15)
        s.add(d)
        await s.flush()
        t = datetime.now(timezone.utc)
        s.add(GpsPoint(device_id=d.id, gps_time=t, organization_id=org, lat=1.0, lon=1.0, received_at=t))
        await s.commit()
        s.add(GpsPoint(device_id=d.id, gps_time=t, organization_id=org, lat=2.0, lon=2.0, received_at=t))
        with pytest.raises(IntegrityError):
            await s.commit()


async def test_partition_maintenance_create_route_and_drop(factories):
    _, _, owner = factories                      # DDL jadval egasi roli bilan (API roli egasi emas)
    org = await make_org(owner)
    async with owner() as s:
        assert await retention.ensure_partitions(s, date(2031, 5, 1), 2) == 3
    async with owner() as s:
        d = Device(organization_id=org, imei="8" * 15)
        s.add(d)
        await s.flush()
        t = datetime(2031, 5, 10, 12, tzinfo=timezone.utc)
        s.add(GpsPoint(device_id=d.id, gps_time=t, organization_id=org, lat=1.0, lon=1.0, received_at=t))
        await s.commit()
        assert (await s.execute(text("SELECT tableoid::regclass::text FROM gps_points WHERE device_id=:d"), {"d": d.id})).scalar() == "gps_points_2031_05"
    async with owner() as s:
        dropped = await retention.drop_old_partitions(s, date(2033, 1, 1), 30)
        assert "gps_points_2031_05" in dropped and "gps_points_default" not in dropped
        left = set((await s.execute(text("SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid=i.inhrelid"))).scalars())
        assert "gps_points_default" in left and "gps_points_2031_05" not in left


async def test_api_role_cannot_create_partitions_documented_limitation(factories):
    api, _, _ = factories
    async with api() as s:
        with pytest.raises(DBAPIError):          # egasi emas: DDL ruxsati yo'q. Shuning uchun MAINTENANCE_DATABASE_URL kerak
            await retention.ensure_partitions(s, date(2032, 1, 1), 0)


async def test_audit_log_is_append_only(factories):
    api, _, owner = factories
    async with api() as s:
        s.add(AuditLog(action="pg.test", actor_id=None, organization_id=None, ip="1.1.1.1"))
        await s.commit()
    async with api() as s:
        with pytest.raises(DBAPIError):
            await s.execute(text("UPDATE audit_log SET action = 'tampered' WHERE action = 'pg.test'"))
    async with owner() as s:                     # egasi/superuser ham trigger tufayli o'chira olmaydi
        with pytest.raises(DBAPIError):
            await s.execute(text("DELETE FROM audit_log WHERE action = 'pg.test'"))
