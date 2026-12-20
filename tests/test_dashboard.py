from datetime import datetime, timedelta, timezone

from models import Device, Vehicle
from tests.conftest import auth_header


async def _fleet(session_factory, seed):
    now = datetime.now(timezone.utc)
    async with session_factory() as s:
        va = [Vehicle(organization_id=seed["org_a"], plate_number=p) for p in ("A1", "A2", "A3", "A4")]
        vb = Vehicle(organization_id=seed["org_b"], plate_number="B1")
        s.add_all([*va, vb])
        await s.flush()
        s.add_all([
            Device(organization_id=seed["org_a"], imei="1", vehicle_id=va[0].id, last_seen_at=now, last_speed_kmh=60),
            Device(organization_id=seed["org_a"], imei="2", vehicle_id=va[1].id, last_seen_at=now, last_speed_kmh=0),
            Device(organization_id=seed["org_a"], imei="3", vehicle_id=va[2].id, last_seen_at=now - timedelta(hours=3), last_speed_kmh=80),
            Device(organization_id=seed["org_a"], imei="4"),  # biriktirilmagan, hech qachon ulanmagan
            Device(organization_id=seed["org_b"], imei="5", vehicle_id=vb.id, last_seen_at=now, last_speed_kmh=50),
        ])
        await s.commit()


async def test_dashboard_counts_from_db_and_tenant_scoped(client, seed, session_factory):
    await _fleet(session_factory, seed)
    h = await auth_header(client, "admin_a@x.uz")
    d = (await client.get("/api/v1/dashboard", headers=h)).json()
    assert d["vehicles_total"] == 4
    assert d["vehicles_moving"] == 1 and d["vehicles_stopped"] == 1
    assert d["vehicles_offline"] == 2  # offline qurilma + qurilmasiz transport
    assert d["devices_total"] == 4 and d["devices_online"] == 2 and d["devices_offline"] == 2
    assert d["devices_unattached"] == 1


async def test_stale_speed_not_counted_as_moving(client, seed, session_factory):
    await _fleet(session_factory, seed)
    h = await auth_header(client, "admin_a@x.uz")
    d = (await client.get("/api/v1/dashboard", headers=h)).json()
    assert d["vehicles_moving"] == 1  # 3 soat oldingi 80 km/soat hisobga olinmaydi


async def test_unavailable_metrics_are_null_not_fake(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    d = (await client.get("/api/v1/dashboard", headers=h)).json()
    assert d["distance_today_km"] is None and d["trips_today"] is None and d["new_alerts"] is None


async def test_super_admin_sees_all_orgs(client, seed, session_factory):
    await _fleet(session_factory, seed)
    h = await auth_header(client, "root@x.uz")
    assert (await client.get("/api/v1/dashboard", headers=h)).json()["vehicles_total"] == 5


async def test_dashboard_requires_auth(client, seed):
    assert (await client.get("/api/v1/dashboard")).status_code == 401
