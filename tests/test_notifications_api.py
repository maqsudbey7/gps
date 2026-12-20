import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from models import AuditLog, Device, GeofenceEvent, GeofenceState, Notification, NotificationDelivery, NotificationRule, Vehicle
from tests.conftest import auth_header

G, R, N = "/api/v1/geofences", "/api/v1/notification-rules", "/api/v1/notifications"
NOW = datetime.now(timezone.utc)
CIRCLE = {"name": "Ombor", "shape": "circle", "center_lat": 41.3, "center_lon": 69.2, "radius_m": 300}
SQUARE = [[41.0, 69.0], [41.0, 69.01], [41.01, 69.01], [41.01, 69.0]]


async def hdrs(client, *emails):
    return [await auth_header(client, e) for e in emails]


async def mkveh(sf, org, plate="A1"):
    async with sf() as s:
        v = Vehicle(organization_id=org, plate_number=plate)
        s.add(v)
        await s.commit()
        return v.id


# ================= geozona API =================
async def test_geofence_crud_validation_and_audit(client, seed, session_factory, session):
    h = await auth_header(client, "disp_a@x.uz")
    vid = await mkveh(session_factory, seed["org_a"])
    r = await client.post(G, headers=h, json={**CIRCLE, "vehicle_ids": [str(vid)], "schedule": {"days": [0, 1, 2], "from": "08:00", "to": "18:00"}})
    assert r.status_code == 201, r.text
    g = r.json()
    assert g["vehicle_ids"] == [str(vid)] and g["schedule"] == {"days": [0, 1, 2], "from": "08:00", "to": "18:00"} and g["hysteresis_m"] == 20
    assert g["polygon"] is None
    poly = await client.post(G, headers=h, json={"name": "Hudud", "shape": "polygon", "polygon": SQUARE, "all_vehicles": True})
    assert poly.status_code == 201 and poly.json()["center_lat"] is None and poly.json()["all_vehicles"] is True
    bad = [
        {**CIRCLE, "radius_m": 5}, {**CIRCLE, "radius_m": 500_000}, {**CIRCLE, "center_lat": None}, {**CIRCLE, "center_lat": 95},
        {"name": "x", "shape": "polygon"}, {"name": "x", "shape": "polygon", "polygon": SQUARE[:2]},
        {"name": "x", "shape": "polygon", "polygon": [[41.0, 69.0], [41.01, 69.01], [41.01, 69.0], [41.0, 69.01]]},   # kesishuvchi
        {"name": "x", "shape": "polygon", "polygon": [[41, 69], [41.00001, 69.00001], [41.00002, 69.00002]]},          # yuza ~0
        {"name": "x", "shape": "polygon", "polygon": [[41, 69], [41, 200], [42, 69]]},
        {**CIRCLE, "name": ""}, {**CIRCLE, "shape": "ellipse"}, {**CIRCLE, "confirm_points": 0}, {**CIRCLE, "hysteresis_m": -1},
        {**CIRCLE, "schedule": {"days": [7], "from": "08:00", "to": "18:00"}}, {**CIRCLE, "schedule": {"from": "8:00", "to": "18:00"}},
    ]
    for b in bad:
        assert (await client.post(G, headers=h, json=b)).status_code == 422, b
    up = await client.put(f"{G}/{g['id']}", headers=h, json={**CIRCLE, "name": "Yangi ombor", "radius_m": 450})
    assert up.status_code == 200 and up.json()["name"] == "Yangi ombor" and up.json()["vehicle_ids"] == [] and up.json()["schedule"] is None
    a = (await session.execute(select(AuditLog).where(AuditLog.action == "geofence.update"))).scalar_one()
    assert a.before["radius_m"] == 300 and a.after["radius_m"] == 450
    assert (await client.delete(f"{G}/{g['id']}", headers=h)).status_code == 204
    assert (await client.get(G, headers=h)).json()["total"] == 1
    assert (await client.get(G, headers=h, params={"archived": True})).json()["total"] == 1
    assert (await client.put(f"{G}/{g['id']}", headers=h, json=CIRCLE)).status_code == 409
    assert (await client.post(f"{G}/{g['id']}/restore", headers=h)).json()["archived_at"] is None


async def test_geofence_permissions_and_tenant_isolation(client, seed, session_factory):
    ha, hb, hv = (await hdrs(client, *("admin_a@x.uz", "admin_b@x.uz", "viewer_a@x.uz")))
    g = (await client.post(G, headers=ha, json=CIRCLE)).json()
    assert (await client.get(G, headers=hv)).status_code == 200
    assert (await client.post(G, headers=hv, json=CIRCLE)).status_code == 403
    assert (await client.delete(f"{G}/{g['id']}", headers=hv)).status_code == 403
    assert (await client.get(G, headers=hb)).json()["total"] == 0
    for m, url in (("get", f"{G}/{g['id']}"), ("put", f"{G}/{g['id']}"), ("delete", f"{G}/{g['id']}"), ("get", f"{G}/{g['id']}/events")):
        r = await client.request(m, url, headers=hb, **({"json": CIRCLE} if m == "put" else {}))
        assert r.status_code == 404, (m, url)
    vid_a = await mkveh(session_factory, seed["org_a"])
    assert (await client.post(G, headers=hb, json={**CIRCLE, "vehicle_ids": [str(vid_a)]})).status_code == 404   # boshqa tashkilot transporti
    assert (await client.get(G)).status_code == 401


async def test_geofence_geometry_change_resets_state(client, seed, session_factory):
    h = await auth_header(client, "admin_a@x.uz")
    vid = await mkveh(session_factory, seed["org_a"])
    g = (await client.post(G, headers=h, json={**CIRCLE, "vehicle_ids": [str(vid)]})).json()
    async with session_factory() as s:
        s.add(GeofenceState(geofence_id=uuid.UUID(g["id"]), vehicle_id=vid, organization_id=seed["org_a"], inside=True, since=NOW))
        await s.commit()
    await client.put(f"{G}/{g['id']}", headers=h, json={**CIRCLE, "name": "Nom o'zgardi", "vehicle_ids": [str(vid)]})   # geometriya o'zgarmadi
    async with session_factory() as s:
        assert len((await s.execute(select(GeofenceState))).scalars().all()) == 1
    await client.put(f"{G}/{g['id']}", headers=h, json={**CIRCLE, "center_lat": 41.9, "vehicle_ids": [str(vid)]})        # joyi o'zgardi
    async with session_factory() as s:
        assert (await s.execute(select(GeofenceState))).scalars().all() == []


async def test_geofence_events_endpoint_with_stats(client, seed, session_factory):
    h = await auth_header(client, "viewer_a@x.uz")
    ha = await auth_header(client, "admin_a@x.uz")
    vid = await mkveh(session_factory, seed["org_a"], "EV1")
    g = (await client.post(G, headers=ha, json=CIRCLE)).json()
    gid = uuid.UUID(g["id"])
    t = NOW - timedelta(hours=2)
    async with session_factory() as s:
        for i, (k, dur) in enumerate([("enter", None), ("exit", 1800), ("enter", None), ("exit", 600)]):
            s.add(GeofenceEvent(organization_id=seed["org_a"], geofence_id=gid, vehicle_id=vid, kind=k, at=t + timedelta(minutes=20 * i),
                                lat=41.3, lon=69.2, duration_s=dur))
        await s.commit()
    r = (await client.get(f"{G}/{g['id']}/events", headers=h)).json()
    assert r["total"] == 4 and r["stats"] == {"visits": 2, "total_inside_s": 2400}
    assert r["items"][0]["vehicle_plate"] == "EV1" and r["items"][0]["kind"] == "exit" and r["items"][0]["at"].endswith(("Z", "+00:00"))
    assert (await client.get(f"{G}/{g['id']}/events", headers=h, params={"date_from": "2000-01-01", "date_to": "2000-01-02"})).json()["total"] == 0


# ================= qoidalar =================
async def test_kinds_catalog_lists_params_and_notes(client, seed):
    h = await auth_header(client, "viewer_a@x.uz")
    ks = {k["kind"]: k for k in (await client.get(f"{R}/kinds", headers=h)).json()["kinds"]}
    assert ks["speed_limit"]["implemented"] is True and ks["speed_limit"]["params"]["speed_limit_kmh"]["default"] == 90
    assert ks["sos"]["implemented"] is True and "sos_io" in ks["sos"]["note"]
    assert ks["device_malfunction"]["implemented"] is True and ks["device_malfunction"]["params"]["no_fix_minutes"]["default"] == 15
    assert ks["geofence_enter"]["geofence_filter"] is True


async def test_rule_creation_validation_and_permissions(client, seed, session_factory):
    hd, hv, hb = (await hdrs(client, *("disp_a@x.uz", "viewer_a@x.uz", "admin_b@x.uz")))
    ok = await client.post(R, headers=hd, json={"name": "Tezlik 80", "kind": "speed_limit", "params": {"speed_limit_kmh": 80}, "channels": ["web", "email"]})
    assert ok.status_code == 201, ok.text
    r = ok.json()
    assert r["params"] == {"speed_limit_kmh": 80, "min_duration_s": 10} and r["roles"] == ["org_admin", "manager", "dispatcher"]   # default qo'shildi
    for body, why in [
        ({"name": "a", "kind": "bogus"}, "noma'lum tur"),
        ({"name": "a", "kind": "device_malfunction", "params": {"no_fix_minutes": 1}}, "chegaradan past"),
        ({"name": "a", "kind": "speed_limit", "params": {"speed_limit_kmh": 5}}, "chegaradan past"),
        ({"name": "a", "kind": "speed_limit", "params": {"speed_limit_kmh": True}}, "bool"),
        ({"name": "a", "kind": "speed_limit", "params": {"foo": 1}}, "noma'lum param"),
        ({"name": "a", "kind": "speed_limit", "channels": ["pigeon"]}, "kanal"),
        ({"name": "a", "kind": "speed_limit", "channels": []}, "bo'sh kanal"),
        ({"name": "a", "kind": "speed_limit", "roles": ["root"]}, "rol"),
        ({"name": "a", "kind": "speed_limit", "cooldown_s": -1}, "cooldown"),
        ({"name": "a", "kind": "ignition_on", "params": {"geofence_ids": "x"}}, "geofence_ids faqat geozona turlarida"),
        ({"name": "a", "kind": "geofence_enter", "params": {"geofence_ids": "x"}}, "geofence_ids turi"),
    ]:
        assert (await client.post(R, headers=hd, json=body)).status_code == 422, why
    assert (await client.post(R, headers=hv, json={"name": "a", "kind": "ignition_on"})).status_code == 403
    assert (await client.get(R, headers=hv)).status_code == 200
    assert (await client.get(R, headers=hb)).json() == []                                   # B tashkilot ko'rmaydi
    for m in ("patch", "delete"):
        assert (await client.request(m, f"{R}/{r['id']}", headers=hb, **({"json": {"enabled": False}} if m == "patch" else {}))).status_code == 404
    other = await mkveh(session_factory, seed["org_b"], "B1")
    assert (await client.post(R, headers=hd, json={"name": "a", "kind": "ignition_on", "vehicle_ids": [str(other)]})).status_code == 404


async def test_rule_update_delete_keep_history_and_audit(client, seed, session_factory, session):
    h = await auth_header(client, "admin_a@x.uz")
    r = (await client.post(R, headers=h, json={"name": "Kalit", "kind": "ignition_on"})).json()
    up = await client.patch(f"{R}/{r['id']}", headers=h, json={"enabled": False, "channels": ["web", "telegram"], "cooldown_s": 60})
    assert up.status_code == 200 and up.json()["enabled"] is False and up.json()["channels"] == ["web", "telegram"]
    assert (await client.patch(f"{R}/{r['id']}", headers=h, json={"params": {"x": 1}})).status_code == 422
    async with session_factory() as s:
        uid = (await s.execute(select(Notification.user_id).limit(1))).scalar_one_or_none()
        user = (await s.execute(select(__import__("models").User).where(__import__("models").User.email == "admin_a@x.uz"))).scalar_one()
        s.add(Notification(organization_id=seed["org_a"], user_id=user.id, rule_id=uuid.UUID(r["id"]), kind="ignition_on", title="t", body="b",
                           event_at=NOW, created_at=NOW))
        await s.commit()
    assert (await client.delete(f"{R}/{r['id']}", headers=h)).status_code == 204
    async with session_factory() as s:
        n = (await s.execute(select(Notification))).scalar_one()
        assert n.rule_id is None                                 # bildirishnoma tarixi saqlandi
    actions = [a.action for a in (await session.execute(select(AuditLog).where(AuditLog.entity == "notification_rule"))).scalars()]
    assert {"notification_rule.create", "notification_rule.update", "notification_rule.delete"} <= set(actions)


# ================= inbox =================
async def seed_notifs(sf, seed, n_admin=3, n_viewer=1):
    async with sf() as s:
        admin = (await s.execute(select(__import__("models").User).where(__import__("models").User.email == "admin_a@x.uz"))).scalar_one()
        viewer = (await s.execute(select(__import__("models").User).where(__import__("models").User.email == "viewer_a@x.uz"))).scalar_one()
        ids = []
        for u, n in ((admin, n_admin), (viewer, n_viewer)):
            for i in range(n):
                x = Notification(organization_id=seed["org_a"], user_id=u.id, kind="speed_limit" if i % 2 else "offline", title=f"T{i}", body="b",
                                 event_at=NOW, created_at=NOW + timedelta(seconds=i))
                s.add(x)
                await s.flush()
                s.add(NotificationDelivery(organization_id=seed["org_a"], notification_id=x.id, channel="web", status="sent"))
                s.add(NotificationDelivery(organization_id=seed["org_a"], notification_id=x.id, channel="telegram", status="failed",
                                           detail="HTTP 401", attempts=3))
                ids.append((u.email, x.id))
        await s.commit()
        return ids


async def test_inbox_is_private_countable_and_markable(client, seed, session_factory):
    ids = await seed_notifs(session_factory, seed)
    ha, hv = await auth_header(client, "admin_a@x.uz"), await auth_header(client, "viewer_a@x.uz")
    assert (await client.get(f"{N}/unread-count", headers=ha)).json() == {"unread": 3}
    assert (await client.get(f"{N}/unread-count", headers=hv)).json() == {"unread": 1}
    inbox = (await client.get(N, headers=ha, params={"page_size": 2})).json()
    assert inbox["total"] == 3 and len(inbox["items"]) == 2 and inbox["items"][0]["title"] == "T2"      # yangisi birinchi
    assert (await client.get(N, headers=ha, params={"kind": "speed_limit"})).json()["total"] == 1
    mine, theirs = next(i for e, i in ids if e == "admin_a@x.uz"), next(i for e, i in ids if e == "viewer_a@x.uz")
    assert (await client.post(f"{N}/{theirs}/read", headers=ha)).status_code == 404                    # boshqa foydalanuvchiniki
    assert (await client.get(f"{N}/{theirs}/deliveries", headers=ha)).status_code == 404
    assert (await client.post(f"{N}/{mine}/read", headers=ha)).status_code == 204
    assert (await client.get(f"{N}/unread-count", headers=ha)).json() == {"unread": 2}
    assert (await client.get(N, headers=ha, params={"unread": True})).json()["total"] == 2
    assert (await client.post(f"{N}/read-all", headers=ha)).status_code == 204
    assert (await client.get(f"{N}/unread-count", headers=ha)).json() == {"unread": 0}
    assert (await client.get(f"{N}/unread-count", headers=hv)).json() == {"unread": 1}                # boshqaniki tegilmadi
    d = (await client.get(f"{N}/{mine}/deliveries", headers=ha)).json()
    assert {(x["channel"], x["status"]) for x in d} == {("web", "sent"), ("telegram", "failed")}
    assert (await client.get(N)).status_code == 401


async def test_delivery_log_for_managers_only_and_tenant_scoped(client, seed, session_factory):
    await seed_notifs(session_factory, seed)
    ha, hv, hb = (await hdrs(client, *("admin_a@x.uz", "viewer_a@x.uz", "admin_b@x.uz")))
    assert (await client.get("/api/v1/notification-deliveries", headers=hv)).status_code == 403
    log = (await client.get("/api/v1/notification-deliveries", headers=ha, params={"status": "failed"})).json()
    assert log["total"] == 4 and {i["detail"] for i in log["items"]} == {"HTTP 401"} and log["items"][0]["recipient"].endswith("@x.uz")
    assert (await client.get("/api/v1/notification-deliveries", headers=hb)).json()["total"] == 0
    assert (await client.get("/api/v1/notification-deliveries", headers=ha, params={"status": "bogus"})).status_code == 422
    assert (await client.get("/api/v1/notification-deliveries", headers=ha, params={"channel": "web"})).json()["total"] == 4


async def test_telegram_chat_id_setting_and_channels_info(client, seed, session):
    h = await auth_header(client, "viewer_a@x.uz")
    for bad in ("abc", "12", "1" * 30, "12 34"):
        assert (await client.put(f"{N}/settings", headers=h, json={"telegram_chat_id": bad})).status_code == 422, bad
    assert (await client.put(f"{N}/settings", headers=h, json={"telegram_chat_id": " -1001234567890 "})).status_code == 204
    ch = (await client.get(f"{N}/channels", headers=h)).json()
    st = {c["channel"]: c for c in ch["channels"]}
    assert st["web"]["available"] and st["sms"]["available"] is False and st["sms"]["note"] and ch["my_telegram_chat_id_set"] is True
    assert st["email"]["available"] is False and st["email"]["note"]                    # SMTP sozlanmagan: halol javob
    assert (await client.put(f"{N}/settings", headers=h, json={"telegram_chat_id": ""})).status_code == 204
    assert (await client.get(f"{N}/channels", headers=h)).json()["my_telegram_chat_id_set"] is False


async def test_events_history_filters_and_isolation(client, seed, session_factory):
    from models import Event
    va, vb = await mkveh(session_factory, seed["org_a"], "EA"), await mkveh(session_factory, seed["org_b"], "EB")
    async with session_factory() as s:
        for org, v, k, off in ((seed["org_a"], va, "speed_limit", 1), (seed["org_a"], va, "offline", 2), (seed["org_b"], vb, "speed_limit", 1)):
            s.add(Event(organization_id=org, vehicle_id=v, kind=k, at=NOW - timedelta(hours=off), lat=41, lon=69, data={"x": 1}))
        await s.commit()
    ha, hb = await auth_header(client, "viewer_a@x.uz"), await auth_header(client, "admin_b@x.uz")
    r = (await client.get("/api/v1/events", headers=ha)).json()
    assert r["total"] == 2 and r["items"][0]["kind"] == "speed_limit" and r["items"][0]["label"] == "Tezlik chegarasidan oshish"
    assert (await client.get("/api/v1/events", headers=ha, params={"kind": "offline"})).json()["total"] == 1
    assert (await client.get("/api/v1/events", headers=ha, params={"vehicle_id": str(vb)})).json()["total"] == 0
    assert (await client.get("/api/v1/events", headers=hb)).json()["total"] == 1
    assert (await client.get("/api/v1/events")).status_code == 401


async def test_phone_setting_validation_and_partial_updates(client, seed):
    h = await auth_header(client, "viewer_a@x.uz")
    for bad in ("12345", "abc", "+99890123456", "+9989012345678", "+1 202 555 0100"):
        assert (await client.put(f"{N}/settings", headers=h, json={"phone": bad})).status_code == 422, bad
    assert (await client.put(f"{N}/settings", headers=h, json={"phone": "+998 90 123-45-67"})).status_code == 204
    assert (await client.put(f"{N}/settings", headers=h, json={"telegram_chat_id": "123456789"})).status_code == 204   # telefon tegilmadi
    ch = (await client.get(f"{N}/channels", headers=h)).json()
    assert ch["my_phone_set"] is True and ch["my_telegram_chat_id_set"] is True
    assert (await client.put(f"{N}/settings", headers=h, json={"phone": None})).status_code == 204
    ch = (await client.get(f"{N}/channels", headers=h)).json()
    assert ch["my_phone_set"] is False and ch["my_telegram_chat_id_set"] is True
