from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from models import AuditLog, Device, RawPacket
from tests.conftest import auth_header

DV, SM, VH = "/api/v1/devices", "/api/v1/sim-cards", "/api/v1/vehicles"
IMEI1, IMEI2 = "356938035643809", "490154203237518"


async def mkdev(client, h, imei=IMEI1, **kw):
    r = await client.post(DV, headers=h, json={"imei": imei, **kw})
    assert r.status_code == 201, r.text
    return r.json()


async def mksim(client, h, phone="+998901234567", **kw):
    r = await client.post(SM, headers=h, json={"phone": phone, **kw})
    assert r.status_code == 201, r.text
    return r.json()


async def mkveh(client, h, plate="80A123BC"):
    return (await client.post(VH, headers=h, json={"plate_number": plate})).json()


async def test_device_crud_and_imei_validation(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    for bad in ("123", "35693803564380a", "3569380356438099", ""):
        assert (await client.post(DV, headers=h, json={"imei": bad})).status_code == 422, bad
    assert (await client.post(DV, headers=h, json={"imei": IMEI1, "protocol": "unknown"})).status_code == 422
    d = await mkdev(client, h, f" {IMEI1[:7]} {IMEI1[7:]} ", model="FMB920", manufacturer="Teltonika", protocol="teltonika")
    assert d["imei"] == IMEI1 and d["connection_status"] == "offline"
    r = await client.patch(f"{DV}/{d['id']}", headers=h, json={"firmware": "03.27", "config": {"interval_s": 30}})
    assert r.status_code == 200 and r.json()["firmware"] == "03.27" and r.json()["config"] == {"interval_s": 30}
    big = {"x": "a" * 20_000}
    assert (await client.patch(f"{DV}/{d['id']}", headers=h, json={"config": big})).status_code == 422


async def test_imei_unique_globally_without_leaking_other_org(client, seed):
    ha = await auth_header(client, "admin_a@x.uz")
    hb = await auth_header(client, "admin_b@x.uz")
    await mkdev(client, ha)
    r = await client.post(DV, headers=hb, json={"imei": IMEI1})
    assert r.status_code == 409
    assert "tashkilot" not in r.json()["detail"].lower()
    assert (await client.get(DV, headers=hb)).json()["total"] == 0  # B ko'rmaydi


async def test_permissions(client, seed):
    ha = await auth_header(client, "admin_a@x.uz")
    hd = await auth_header(client, "disp_a@x.uz")
    hv = await auth_header(client, "viewer_a@x.uz")
    d = await mkdev(client, ha)
    for h in (hd, hv):
        assert (await client.get(DV, headers=h)).status_code == 200
        assert (await client.post(DV, headers=h, json={"imei": IMEI2})).status_code == 403
        assert (await client.post(f"{DV}/{d['id']}/detach", headers=h)).status_code == 403
        assert (await client.delete(f"{DV}/{d['id']}", headers=h)).status_code == 403
        assert (await client.post(SM, headers=h, json={"phone": "+998900000000"})).status_code == 403
    assert (await client.get(DV)).status_code == 401


async def test_tenant_isolation_devices_and_sims(client, seed):
    ha = await auth_header(client, "admin_a@x.uz")
    hb = await auth_header(client, "admin_b@x.uz")
    d, s, v = await mkdev(client, ha), await mksim(client, ha), await mkveh(client, ha)
    for method, url in [("get", f"{DV}/{d['id']}"), ("patch", f"{DV}/{d['id']}"), ("delete", f"{DV}/{d['id']}"),
                        ("get", f"{DV}/{d['id']}/diagnostics"), ("get", f"{DV}/{d['id']}/history"),
                        ("get", f"{SM}/{s['id']}"), ("delete", f"{SM}/{s['id']}")]:
        r = await client.request(method, url, headers=hb, **({"json": {}} if method == "patch" else {}))
        assert r.status_code == 404, (method, url)
    # B o'z qurilmasini A ning transportiga / SIM'iga bog'lay olmaydi
    db = await mkdev(client, hb, IMEI2)
    assert (await client.post(f"{DV}/{db['id']}/attach", headers=hb, json={"vehicle_id": v["id"]})).status_code == 404
    assert (await client.patch(f"{DV}/{db['id']}", headers=hb, json={"sim_card_id": s["id"]})).status_code == 404


async def test_attach_detach_history_and_rules(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    d1, d2 = await mkdev(client, h, IMEI1), await mkdev(client, h, IMEI2)
    v1, v2 = await mkveh(client, h, "01A001AA"), await mkveh(client, h, "01A002AA")
    r = await client.post(f"{DV}/{d1['id']}/attach", headers=h, json={"vehicle_id": v1["id"]})
    assert r.status_code == 200 and r.json()["vehicle_plate"] == "01A001AA"
    assert (await client.post(f"{DV}/{d1['id']}/attach", headers=h, json={"vehicle_id": v1["id"]})).status_code == 200  # idempotent
    assert (await client.post(f"{DV}/{d1['id']}/attach", headers=h, json={"vehicle_id": v2["id"]})).status_code == 409  # avval ajrating
    assert (await client.post(f"{DV}/{d2['id']}/attach", headers=h, json={"vehicle_id": v1["id"]})).status_code == 409  # transport band
    assert (await client.post(f"{DV}/{d1['id']}/detach", headers=h)).json()["vehicle_id"] is None
    assert (await client.post(f"{DV}/{d1['id']}/attach", headers=h, json={"vehicle_id": v2["id"]})).status_code == 200
    hist = (await client.get(f"{DV}/{d1['id']}/history", headers=h)).json()
    assert len(hist) == 2 and sum(1 for a in hist if a["valid_to"] is None) == 1
    assert (await client.get(f"{DV}?attached=false", headers=h)).json()["total"] == 1


async def test_archive_detaches_and_frees_sim_but_keeps_imei_reserved(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    s = await mksim(client, h)
    d = await mkdev(client, h, sim_card_id=s["id"])
    v = await mkveh(client, h)
    await client.post(f"{DV}/{d['id']}/attach", headers=h, json={"vehicle_id": v["id"]})
    assert (await client.delete(f"{DV}/{d['id']}", headers=h)).status_code == 204
    assert (await client.get(f"{VH}/{v['id']}", headers=h)).status_code == 200
    assert (await client.delete(f"{VH}/{v['id']}", headers=h)).status_code == 204  # endi qurilma yo'q, arxivlash mumkin
    assert (await client.get(f"{SM}/{s['id']}", headers=h)).json()["device_id"] is None
    assert (await client.post(DV, headers=h, json={"imei": IMEI1})).status_code == 409  # IMEI band
    assert (await client.get(DV, headers=h, params={"archived": True})).json()["total"] == 1
    assert (await client.patch(f"{DV}/{d['id']}", headers=h, json={"model": "x"})).status_code == 409
    assert (await client.post(f"{DV}/{d['id']}/restore", headers=h)).json()["archived_at"] is None


async def test_sim_rules(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    s = await mksim(client, h, "998 90 123 45 67", iccid="8998 6012 3456 7890 123")
    assert s["phone"] == "+998901234567" and s["iccid"] == "8998601234567890123"
    assert (await client.post(SM, headers=h, json={"phone": "+998901234567"})).status_code == 409
    assert (await client.post(SM, headers=h, json={"phone": "+998907777777", "iccid": "8998601234567890123"})).status_code == 409
    assert (await client.post(SM, headers=h, json={"phone": "abc"})).status_code == 422
    assert (await client.post(SM, headers=h, json={"phone": "+998907777777", "iccid": "12"})).status_code == 422
    bad = {"phone": "+998907777777", "activated_on": "2026-05-01", "expires_on": "2026-01-01"}
    assert (await client.post(SM, headers=h, json=bad)).status_code == 422
    assert (await client.patch(f"{SM}/{s['id']}", headers=h, json={"activated_on": "2026-05-01", "expires_on": "2026-01-01"})).status_code == 422
    d1, d2 = await mkdev(client, h, IMEI1, sim_card_id=s["id"]), await mkdev(client, h, IMEI2)
    # bitta SIM ikkita qurilmada bo'lmaydi
    assert (await client.patch(f"{DV}/{d2['id']}", headers=h, json={"sim_card_id": s["id"]})).status_code == 409
    assert (await client.post(DV, headers=h, json={"imei": "111111111111119", "sim_card_id": s["id"]})).status_code == 409
    assert (await client.delete(f"{SM}/{s['id']}", headers=h)).status_code == 409  # qurilmada
    assert (await client.get(SM, headers=h, params={"free": True})).json()["total"] == 0
    assert (await client.get(f"{SM}/{s['id']}", headers=h)).json()["device_imei"] == IMEI1
    await client.patch(f"{DV}/{d1['id']}", headers=h, json={"sim_card_id": None})
    assert (await client.delete(f"{SM}/{s['id']}", headers=h)).status_code == 204
    assert (await client.post(f"{SM}/{s['id']}/restore", headers=h)).json()["archived_at"] is None


async def test_connection_status_and_filter(client, seed, session_factory):
    h = await auth_header(client, "admin_a@x.uz")
    now = datetime.now(timezone.utc)
    async with session_factory() as s:
        s.add_all([Device(organization_id=seed["org_a"], imei="1", last_seen_at=now),
                   Device(organization_id=seed["org_a"], imei="2", last_seen_at=now - timedelta(minutes=10)),
                   Device(organization_id=seed["org_a"], imei="3", last_seen_at=now - timedelta(hours=5)),
                   Device(organization_id=seed["org_a"], imei="4")])
        await s.commit()
    items = (await client.get(DV, headers=h)).json()["items"]
    assert {i["imei"]: i["connection_status"] for i in items} == {"1": "online", "2": "stale", "3": "offline", "4": "offline"}
    for conn, expect in (("online", 1), ("stale", 1), ("offline", 2)):
        assert (await client.get(DV, headers=h, params={"connection": conn})).json()["total"] == expect, conn
    assert (await client.get(DV, headers=h, params={"connection": "bogus"})).status_code == 422


async def test_diagnostics_without_and_with_packets(client, seed, session_factory):
    h = await auth_header(client, "admin_a@x.uz")
    d = await mkdev(client, h)
    r = (await client.get(f"{DV}/{d['id']}/diagnostics", headers=h)).json()
    assert r["has_packet_data"] is False and r["connection_status"] == "offline" and r["seconds_since_last_seen"] is None
    assert r["protocol_verified"] is False
    async with session_factory() as s:
        for res in ("ok", "ok", "checksum_fail"):
            s.add(RawPacket(imei=IMEI1, payload_hex="00" * 200, result=res, protocol="teltonika"))
        await s.commit()
    r = (await client.get(f"{DV}/{d['id']}/diagnostics", headers=h)).json()
    assert r["packets_24h"] == {"ok": 2, "checksum_fail": 1} and len(r["recent_packets"]) == 3
    assert len(r["recent_packets"][0]["payload_hex"]) == 128  # kesiladi


async def test_device_changes_audited(client, seed, session):
    h = await auth_header(client, "admin_a@x.uz")
    d = await mkdev(client, h, firmware="1")
    v = await mkveh(client, h)
    await client.patch(f"{DV}/{d['id']}", headers=h, json={"firmware": "2"})
    await client.post(f"{DV}/{d['id']}/attach", headers=h, json={"vehicle_id": v["id"]})
    rows = (await session.execute(select(AuditLog).where(AuditLog.entity == "device"))).scalars().all()
    actions = {r.action: r for r in rows}
    assert {"device.create", "device.update", "device.attach"} <= set(actions)
    assert actions["device.update"].before["firmware"] == "1" and actions["device.update"].after["firmware"] == "2"
