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


async def test_today_metrics_are_real_zero_when_empty_and_null_for_super_admin(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    d = (await client.get("/api/v1/dashboard", headers=h)).json()
    assert d["distance_today_km"] == 0 and d["trips_today"] == 0 and d["speed_violations_today"] == 0 and d["new_alerts"] == 0
    root = (await client.get("/api/v1/dashboard", headers=await auth_header(client, "root@x.uz"))).json()
    assert root["distance_today_km"] is None and root["trips_today"] is None and root["new_alerts"] is None   # tashkilotsiz: soxta son yo'q


async def test_today_metrics_count_events_and_unread_notifications(client, seed, session_factory):
    from datetime import datetime, timezone
    from models import Event, Notification, Vehicle
    async with session_factory() as s:
        v = Vehicle(organization_id=seed["org_a"], plate_number="DB1AAA")
        s.add(v)
        await s.flush()
        now = datetime.now(timezone.utc)
        s.add_all([Event(organization_id=seed["org_a"], vehicle_id=v.id, kind="speed_limit", at=now),
                   Event(organization_id=seed["org_a"], vehicle_id=v.id, kind="ignition_on", at=now)])
        s.add_all([Notification(organization_id=seed["org_a"], user_id=seed["admin_a"], kind="speed_limit", title="t", body="b", event_at=now),
                   Notification(organization_id=seed["org_a"], user_id=seed["admin_a"], kind="speed_limit", title="t", body="b", event_at=now, read_at=now)])
        await s.commit()
    d = (await client.get("/api/v1/dashboard", headers=await auth_header(client, "admin_a@x.uz"))).json()
    assert d["speed_violations_today"] == 1 and d["new_alerts"] == 1
    d = (await client.get("/api/v1/dashboard", headers=await auth_header(client, "admin_b@x.uz"))).json()   # boshqa tashkilot ta'sirlanmaydi
    assert d["speed_violations_today"] == 0 and d["new_alerts"] == 0


async def test_super_admin_sees_all_orgs(client, seed, session_factory):
    await _fleet(session_factory, seed)
    h = await auth_header(client, "root@x.uz")
    assert (await client.get("/api/v1/dashboard", headers=h)).json()["vehicles_total"] == 5


async def test_dashboard_requires_auth(client, seed):
    assert (await client.get("/api/v1/dashboard")).status_code == 401


async def test_dashboard_get_never_builds_trips_or_writes(client, seed, monkeypatch):
    from services import trips as tsvc

    async def boom(*a, **k):
        raise AssertionError("dashboard GET safar qurmasligi kerak")

    monkeypatch.setattr(tsvc, "ensure_built", boom)
    d = (await client.get("/api/v1/dashboard", headers=await auth_header(client, "admin_a@x.uz"))).json()
    assert d["trips_today"] == 0 and d["distance_today_km"] == 0


async def test_build_recent_builds_only_recently_active_vehicles(session_factory, seed, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from models import Device, Vehicle
    from services import trips as tsvc
    now = datetime.now(timezone.utc)
    async with session_factory() as s:
        va, vb = Vehicle(organization_id=seed["org_a"], plate_number="BR1AAA"), Vehicle(organization_id=seed["org_a"], plate_number="BR2BBB")
        s.add_all([va, vb])
        await s.flush()
        s.add_all([Device(organization_id=seed["org_a"], imei="111111111111111", vehicle_id=va.id, last_seen_at=now - timedelta(minutes=2)),
                   Device(organization_id=seed["org_a"], imei="222222222222222", vehicle_id=vb.id, last_seen_at=now - timedelta(hours=3))])
        await s.commit()
    built = []

    async def fake(session, org, vehicle, days, rules=None):
        built.append(vehicle.plate_number)
        return 1

    monkeypatch.setattr(tsvc, "ensure_built", fake)
    assert await tsvc.build_recent(session_factory, now) == 1 and built == ["BR1AAA"]
