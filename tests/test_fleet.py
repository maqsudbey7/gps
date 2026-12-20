from sqlalchemy import select

from models import AuditLog, Device
from tests.conftest import auth_header

V = "/api/v1/vehicles"
D = "/api/v1/drivers"


async def mkv(client, h, plate="80 A 123 BC", **kw):
    r = await client.post(V, headers=h, json={"plate_number": plate, **kw})
    assert r.status_code == 201, r.text
    return r.json()


async def mkd(client, h, first="Ali", last="Valiyev", **kw):
    r = await client.post(D, headers=h, json={"first_name": first, "last_name": last, **kw})
    assert r.status_code == 201, r.text
    return r.json()


async def test_vehicle_crud_and_plate_normalised(client, seed):
    h = await auth_header(client, "disp_a@x.uz")
    v = await mkv(client, h, brand="Chevrolet", year=2020)
    assert v["plate_number"] == "80A123BC"
    r = await client.patch(f"{V}/{v['id']}", headers=h, json={"odometer_km": 1500.5, "status": "maintenance"})
    assert r.status_code == 200 and r.json()["odometer_km"] == 1500.5 and r.json()["brand"] == "Chevrolet"
    assert (await client.get(f"{V}/{v['id']}", headers=h)).json()["status"] == "maintenance"


async def test_vehicle_validation(client, seed):
    h = await auth_header(client, "disp_a@x.uz")
    for bad in ({"vin": "123"}, {"vin": "1HGCM82633A00435I"}, {"year": 1800}, {"odometer_km": -5}, {"status": "bogus"}):
        assert (await client.post(V, headers=h, json={"plate_number": "01A001AA", **bad})).status_code == 422, bad
    ok = await client.post(V, headers=h, json={"plate_number": "01A001AA", "vin": "1hgcm82633a004352"})
    assert ok.status_code == 201 and ok.json()["vin"] == "1HGCM82633A004352"


async def test_duplicate_plate_409_same_org_but_ok_in_other_org(client, seed):
    ha = await auth_header(client, "admin_a@x.uz")
    hb = await auth_header(client, "admin_b@x.uz")
    await mkv(client, ha, "80A123BC")
    assert (await client.post(V, headers=ha, json={"plate_number": "80a 123 bc"})).status_code == 409
    await mkv(client, hb, "80A123BC")


async def test_viewer_reads_but_cannot_write(client, seed):
    ha = await auth_header(client, "admin_a@x.uz")
    hv = await auth_header(client, "viewer_a@x.uz")
    v = await mkv(client, ha)
    assert (await client.get(V, headers=hv)).status_code == 200
    assert (await client.post(V, headers=hv, json={"plate_number": "XX1"})).status_code == 403
    assert (await client.patch(f"{V}/{v['id']}", headers=hv, json={"name": "x"})).status_code == 403
    assert (await client.delete(f"{V}/{v['id']}", headers=hv)).status_code == 403
    assert (await client.post(D, headers=hv, json={"first_name": "a", "last_name": "b"})).status_code == 403


async def test_tenant_isolation_vehicles_and_drivers(client, seed):
    ha = await auth_header(client, "admin_a@x.uz")
    hb = await auth_header(client, "admin_b@x.uz")
    v = await mkv(client, ha)
    d = await mkd(client, ha)
    assert (await client.get(V, headers=hb)).json()["total"] == 0
    assert (await client.get(D, headers=hb)).json()["total"] == 0
    for method, url, body in [("get", f"{V}/{v['id']}", None), ("patch", f"{V}/{v['id']}", {"name": "x"}),
                              ("delete", f"{V}/{v['id']}", None), ("get", f"{V}/{v['id']}/documents", None),
                              ("get", f"{D}/{d['id']}", None), ("delete", f"{D}/{d['id']}", None)]:
        r = await client.request(method, url, headers=hb, **({"json": body} if body else {}))
        assert r.status_code == 404, (method, url)
    # B tashkilot o'z haydovchisini A tashkilot transportiga biriktira olmaydi
    db = await mkd(client, hb, "Bob", "B")
    assert (await client.post(f"{D}/{db['id']}/assign", headers=hb, json={"vehicle_id": v["id"]})).status_code == 404


async def test_super_admin_has_no_org_context(client, seed):
    h = await auth_header(client, "root@x.uz")
    assert (await client.get(V, headers=h)).status_code == 400


async def test_search_filter_pagination(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    for i in range(25):
        await mkv(client, h, f"01A{i:03d}AA", brand="Isuzu" if i % 2 else "Kia")
    r = (await client.get(V, headers=h, params={"page_size": 10, "page": 3})).json()
    assert r["total"] == 25 and len(r["items"]) == 5
    assert (await client.get(V, headers=h, params={"q": "isuzu"})).json()["total"] == 12
    assert (await client.get(V, headers=h, params={"q": "01A007"})).json()["total"] == 1
    assert (await client.get(V, headers=h, params={"page_size": 1000})).status_code == 422


async def test_archive_restore_and_device_guard(client, seed, session_factory):
    h = await auth_header(client, "admin_a@x.uz")
    v = await mkv(client, h)
    async with session_factory() as s:
        dev = Device(organization_id=seed["org_a"], imei="777", vehicle_id=v["id"] and __import__("uuid").UUID(v["id"]))
        s.add(dev)
        await s.commit()
        dev_id = dev.id
    assert (await client.delete(f"{V}/{v['id']}", headers=h)).status_code == 409  # qurilma biriktirilgan
    async with session_factory() as s:
        (await s.get(Device, dev_id)).vehicle_id = None
        await s.commit()
    assert (await client.delete(f"{V}/{v['id']}", headers=h)).status_code == 204
    assert (await client.get(V, headers=h)).json()["total"] == 0
    assert (await client.get(V, headers=h, params={"archived": True})).json()["total"] == 1
    assert (await client.patch(f"{V}/{v['id']}", headers=h, json={"name": "x"})).status_code == 409
    assert (await client.post(f"{V}/{v['id']}/restore", headers=h)).json()["archived_at"] is None
    assert (await client.get(V, headers=h)).json()["total"] == 1


async def test_documents_and_maintenance(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    v = await mkv(client, h)
    r = await client.post(f"{V}/{v['id']}/documents", headers=h,
                          json={"doc_type": "insurance", "number": "S-1", "issued_on": "2026-01-01", "expires_on": "2027-01-01"})
    assert r.status_code == 201
    bad = await client.post(f"{V}/{v['id']}/documents", headers=h,
                            json={"doc_type": "insurance", "issued_on": "2026-01-01", "expires_on": "2025-01-01"})
    assert bad.status_code == 422
    assert len((await client.get(f"{V}/{v['id']}/documents", headers=h)).json()) == 1
    assert (await client.delete(f"{V}/{v['id']}/documents/{r.json()['id']}", headers=h)).status_code == 204
    assert (await client.get(f"{V}/{v['id']}/documents", headers=h)).json() == []
    m = await client.post(f"{V}/{v['id']}/maintenance", headers=h,
                          json={"kind": "service", "performed_on": "2026-02-01", "description": "Moy almashtirish", "cost": 300000})
    assert m.status_code == 201
    assert len((await client.get(f"{V}/{v['id']}/maintenance", headers=h)).json()) == 1


async def test_driver_assignment_history(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    v1, v2 = await mkv(client, h, "01A001AA"), await mkv(client, h, "01A002AA")
    d1, d2 = await mkd(client, h, "Ali", "A"), await mkd(client, h, "Vali", "B")
    r = await client.post(f"{D}/{d1['id']}/assign", headers=h, json={"vehicle_id": v1["id"]})
    assert r.json()["vehicle_plate"] == "01A001AA"
    # d2 ham v1 ga biriktirilsa, d1 tarixga o'tadi
    await client.post(f"{D}/{d2['id']}/assign", headers=h, json={"vehicle_id": v1["id"]})
    assert (await client.get(f"{D}/{d1['id']}", headers=h)).json()["vehicle_id"] is None
    assert (await client.get(f"{V}/{v1['id']}", headers=h)).json()["driver_name"] == "B Vali"
    # d2 v2 ga o'tsa, v1 bo'sh qoladi
    await client.post(f"{D}/{d2['id']}/assign", headers=h, json={"vehicle_id": v2["id"]})
    assert (await client.get(f"{V}/{v1['id']}", headers=h)).json()["driver_id"] is None
    hist = (await client.get(f"{D}/{d2['id']}/assignments", headers=h)).json()
    assert len(hist) == 2 and sum(1 for a in hist if a["valid_to"] is None) == 1
    await client.post(f"{D}/{d2['id']}/unassign", headers=h)
    assert all(a["valid_to"] for a in (await client.get(f"{D}/{d2['id']}/assignments", headers=h)).json())


async def test_driver_validation_and_archive_closes_assignment(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    assert (await client.post(D, headers=h, json={"first_name": "a", "last_name": "b", "phone": "abc"})).status_code == 422
    v = await mkv(client, h)
    d = await mkd(client, h, phone="+998 90 123-45-67")
    assert d["phone"] == "+998901234567"
    await client.post(f"{D}/{d['id']}/assign", headers=h, json={"vehicle_id": v["id"]})
    assert (await client.delete(f"{D}/{d['id']}", headers=h)).status_code == 204
    assert (await client.get(f"{V}/{v['id']}", headers=h)).json()["driver_id"] is None
    assert (await client.post(f"{D}/{d['id']}/assign", headers=h, json={"vehicle_id": v["id"]})).status_code == 409


async def test_changes_are_audited_with_before_after(client, seed, session):
    h = await auth_header(client, "admin_a@x.uz")
    v = await mkv(client, h, name="Eski")
    await client.patch(f"{V}/{v['id']}", headers=h, json={"name": "Yangi"})
    row = (await session.execute(select(AuditLog).where(AuditLog.action == "vehicle.update"))).scalar_one()
    assert row.before["name"] == "Eski" and row.after["name"] == "Yangi" and row.actor_id


async def test_update_to_existing_plate_is_409(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    await mkv(client, h, "01A001AA")
    v2 = await mkv(client, h, "01A002AA")
    r = await client.patch(f"{V}/{v2['id']}", headers=h, json={"plate_number": "01a 001 aa"})
    assert r.status_code == 409
    assert (await client.get(f"{V}/{v2['id']}", headers=h)).json()["plate_number"] == "01A002AA"


async def test_driver_shift_crud_validation_and_audit(client, seed, session):
    h = await auth_header(client, "admin_a@x.uz")
    shift = {"days": [0, 1, 2, 3, 4], "from": "08:00", "to": "18:00"}
    d = await mkd(client, h, shift=shift)
    assert d["shift"] == shift
    for bad in ({"days": [7], "from": "08:00", "to": "18:00"}, {"days": [], "from": "08:00", "to": "18:00"}, {"from": "8:00", "to": "18:00"},
                {"days": [1], "from": "25:00", "to": "18:00"}):
        assert (await client.post(D, headers=h, json={"first_name": "a", "last_name": "b", "shift": bad})).status_code == 422, bad
    up = await client.patch(f"{D}/{d['id']}", headers=h, json={"shift": {"days": None, "from": "22:00", "to": "06:00"}})
    assert up.status_code == 200 and up.json()["shift"] == {"days": None, "from": "22:00", "to": "06:00"}   # tungi smena
    assert (await client.patch(f"{D}/{d['id']}", headers=h, json={"note": "x"})).json()["shift"]["from"] == "22:00"     # boshqa maydon smenaga tegmaydi
    assert (await client.patch(f"{D}/{d['id']}", headers=h, json={"shift": None})).json()["shift"] is None                # smenani olib tashlash
    a = [x for x in (await session.execute(select(AuditLog).where(AuditLog.action == "driver.update"))).scalars()]
    assert a[0].before["shift"] == shift and a[0].after["shift"]["from"] == "22:00"


async def test_vehicle_fuel_type_and_tank_capacity(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    r = await client.post("/api/v1/vehicles", headers=h, json={"plate_number": "01F001FF", "fuel_type": "diesel", "tank_capacity_l": 300})
    assert r.status_code == 201 and r.json()["fuel_type"] == "diesel" and r.json()["tank_capacity_l"] == 300
    vid = r.json()["id"]
    for bad in ({"fuel_type": "uran"}, {"tank_capacity_l": 0}, {"tank_capacity_l": 99999}):
        assert (await client.patch(f"/api/v1/vehicles/{vid}", headers=h, json=bad)).status_code == 422
    r = await client.patch(f"/api/v1/vehicles/{vid}", headers=h, json={"fuel_type": "methane"})
    assert r.json()["fuel_type"] == "methane" and r.json()["tank_capacity_l"] == 300
