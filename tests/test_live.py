import asyncio
import json
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
import uvicorn
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

import routers.live as live_router
from config import settings
from database import get_session
from gps_gateway.ingest import IngestService
from main import app
from models import Device, Driver, DriverAssignment, Vehicle
from services.live import MemoryBus
from tests.conftest import PASSWORD, auth_header, login
from tests.helpers.packets import utc

NOW = datetime.now(timezone.utc)


# ---------------- REST snapshot ----------------
async def _fleet(sf, seed):
    async with sf() as s:
        mk = lambda p, org=seed["org_a"]: Vehicle(organization_id=org, plate_number=p, name=f"car {p}")
        v = {p: mk(p) for p in ("MOVE", "STOP", "NOGPS", "OLD", "NODEV")}
        vb = mk("FOREIGN", seed["org_b"])
        arch = mk("ARCH")
        arch.archived_at = NOW
        s.add_all([*v.values(), vb, arch])
        await s.flush()
        dv = lambda imei, veh, **kw: Device(organization_id=veh.organization_id, imei=imei, vehicle_id=veh.id, **kw)
        s.add_all([
            dv("1", v["MOVE"], last_seen_at=NOW, last_gps_time=NOW, last_lat=41.0, last_lon=69.0, last_speed_kmh=60,
               last_heading=90, last_ignition=True),
            dv("2", v["STOP"], last_seen_at=NOW, last_gps_time=NOW - timedelta(minutes=1), last_lat=41.1, last_lon=69.1, last_speed_kmh=0),
            # aloqa yangi (heartbeat), lekin koordinata 20 daqiqa eski -> online EMAS
            dv("3", v["NOGPS"], last_seen_at=NOW, last_gps_time=NOW - timedelta(minutes=20), last_lat=41.2, last_lon=69.2, last_speed_kmh=80),
            dv("4", v["OLD"], last_seen_at=NOW - timedelta(hours=5), last_gps_time=NOW - timedelta(hours=5), last_lat=41.3, last_lon=69.3, last_speed_kmh=70),
            dv("5", vb, last_seen_at=NOW, last_gps_time=NOW, last_lat=1, last_lon=1),
        ])
        drv = Driver(organization_id=seed["org_a"], first_name="Ali", last_name="Valiyev")
        s.add(drv)
        await s.flush()
        s.add(DriverAssignment(organization_id=seed["org_a"], driver_id=drv.id, vehicle_id=v["MOVE"].id))
        await s.commit()
        return {k: x.id for k, x in v.items()}


async def test_snapshot_statuses_and_scope(client, seed, session_factory):
    await _fleet(session_factory, seed)
    h = await auth_header(client, "viewer_a@x.uz")
    r = (await client.get("/api/v1/live/vehicles", headers=h)).json()
    by = {v["plate_number"]: v for v in r["vehicles"]}
    assert set(by) == {"MOVE", "STOP", "NOGPS", "OLD", "NODEV"}  # boshqa tashkilot va arxivdagi yo'q
    assert by["MOVE"]["status"] == "online" and by["MOVE"]["moving"] is True and by["MOVE"]["driver_name"] == "Valiyev Ali"
    assert by["MOVE"]["heading"] == 90 and by["MOVE"]["ignition"] is True
    assert by["STOP"]["status"] == "online" and by["STOP"]["moving"] is False
    assert by["NOGPS"]["status"] == "stale" and by["NOGPS"]["moving"] is False  # eskirgan koordinata online emas
    assert by["OLD"]["status"] == "offline" and by["OLD"]["moving"] is False  # eski tezlik harakat emas
    assert by["NODEV"]["status"] == "offline" and by["NODEV"]["has_device"] is False and by["NODEV"]["lat"] is None
    assert r["online_max_minutes"] == settings.online_max_minutes


async def test_snapshot_filters_and_auth(client, seed, session_factory):
    await _fleet(session_factory, seed)
    h = await auth_header(client, "viewer_a@x.uz")
    on = (await client.get("/api/v1/live/vehicles", headers=h, params={"status": "online"})).json()["vehicles"]
    assert {v["plate_number"] for v in on} == {"MOVE", "STOP"}
    q = (await client.get("/api/v1/live/vehicles", headers=h, params={"q": "valiyev"})).json()["vehicles"]
    assert [v["plate_number"] for v in q] == ["MOVE"]
    assert (await client.get("/api/v1/live/vehicles", headers=h, params={"status": "bogus"})).status_code == 422
    assert (await client.get("/api/v1/live/vehicles")).status_code == 401
    root = await auth_header(client, "root@x.uz")
    assert (await client.get("/api/v1/live/vehicles", headers=root)).status_code == 400


# ---------------- WebSocket (haqiqiy server, haqiqiy klient) ----------------
@pytest.fixture
async def srv(session_factory, seed, monkeypatch):
    async def override():
        async with session_factory() as s:
            yield s
    app.dependency_overrides[get_session] = override
    app.state.session_factory = session_factory
    app.state.bus = MemoryBus()
    app.state.live_connections = {}
    app.state.live_ping_interval = 0.3
    monkeypatch.setattr(live_router, "AUTH_TIMEOUT_S", 0.5)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error", lifespan="on"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"ws://127.0.0.1:{port}/api/v1/ws/live", app.state.bus
    server.should_exit = True
    server.force_exit = True  # ochiq WebSocket'lar yopilishni kutib osilib qolmasin
    await asyncio.wait_for(task, 10)
    app.dependency_overrides.clear()
    del app.state.bus


async def token(client, email="viewer_a@x.uz"):
    return (await login(client, email)).json()["access_token"]


async def open_ws(url, tok):
    ws = await connect(url)
    await ws.send(json.dumps({"type": "auth", "token": tok}))
    return ws


async def recv(ws, timeout=3):
    return json.loads(await asyncio.wait_for(ws.recv(), timeout))


async def closed_code(ws, timeout=3):
    """Ulanish `timeout` soniya ichida yopilishini kutadi (ping xabarlari muddatni cho'zmaydi)."""
    async def drain():
        try:
            while True:
                await ws.recv()
        except ConnectionClosed as e:
            return e.rcvd.code if e.rcvd else None
    return await asyncio.wait_for(drain(), timeout)


async def test_ws_hello_snapshot_and_updates_scoped_to_org(client, seed, session_factory, srv):
    url, bus = srv
    ids = await _fleet(session_factory, seed)
    ws = await open_ws(url, await token(client))
    hello = await recv(ws)
    assert hello["type"] == "hello" and hello["online_max_minutes"] == settings.online_max_minutes
    snap = await recv(ws)
    assert snap["type"] == "snapshot" and len(snap["vehicles"]) == 5
    await bus.publish(str(seed["org_b"]), {"vehicle_id": "x", "lat": 1})            # boshqa tashkilot
    await bus.publish(str(seed["org_a"]), {"vehicle_id": None, "lat": 2})           # vehicle'siz qurilma
    await bus.publish(str(seed["org_a"]), {"vehicle_id": str(ids["MOVE"]), "lat": 41.5, "lon": 69.5})
    msg = await recv(ws)
    assert msg["type"] == "position" and msg["lat"] == 41.5  # faqat o'z tashkiloti va vehicle'li
    await ws.close()


async def test_ws_rejects_bad_auth(client, seed, srv):
    url, _ = srv
    ws = await open_ws(url, "not-a-jwt")
    assert await closed_code(ws) == 4401
    ws = await connect(url)  # auth yubormaydi
    assert await closed_code(ws) == 4401
    ws = await connect(url)
    await ws.send(json.dumps({"type": "hello"}))
    assert await closed_code(ws) == 4401
    ws = await connect(url)
    await ws.send("not json")
    assert await closed_code(ws) == 4401
    ws = await connect(url)
    await ws.send("x" * 10_000)
    assert await closed_code(ws) == 1009


async def test_ws_super_admin_without_org_is_forbidden(client, seed, srv):
    url, _ = srv
    ws = await open_ws(url, await token(client, "root@x.uz"))
    assert await closed_code(ws) == 4403


async def test_ws_closes_after_logout(client, seed, srv):
    url, _ = srv
    tok = await token(client)
    ws = await open_ws(url, tok)
    await recv(ws), await recv(ws)
    assert (await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {tok}"})).status_code == 204
    assert await closed_code(ws, 3) == 4401


async def test_ws_closes_when_user_blocked(client, seed, srv):
    url, _ = srv
    ws = await open_ws(url, await token(client))
    await recv(ws), await recv(ws)
    ha = await auth_header(client, "admin_a@x.uz")
    assert (await client.patch(f"/api/v1/users/{seed['viewer_a']}", headers=ha, json={"is_active": False})).status_code == 200
    assert await closed_code(ws, 3) == 4401


async def test_ws_closes_when_token_expires(client, seed, srv):
    url, _ = srv
    tok = await token(client)
    claims = jwt.decode(tok, settings.secret_key, algorithms=["HS256"])
    claims["exp"] = int(time.time()) + 1  # 1 soniyadan keyin tugaydigan, lekin sessiyasi tirik token
    short = jwt.encode(claims, settings.secret_key, algorithm="HS256")
    ws = await open_ws(url, short)
    assert (await recv(ws))["type"] == "hello"
    assert await closed_code(ws, 4) == 4401


async def test_ws_pings_keep_connection_alive(client, seed, srv):
    url, _ = srv
    ws = await open_ws(url, await token(client))
    await recv(ws), await recv(ws)
    assert (await recv(ws))["type"] == "ping"
    await ws.close()


async def test_ws_connection_limit_per_user(client, seed, srv):
    url, _ = srv
    tok = await token(client)
    open_conns = []
    for _ in range(live_router.MAX_CONNECTIONS_PER_USER):
        w = await open_ws(url, tok)
        assert (await recv(w))["type"] == "hello"
        open_conns.append(w)
    extra = await open_ws(url, tok)
    assert await closed_code(extra) == 4429
    await open_conns[0].close()
    await asyncio.sleep(0.2)
    again = await open_ws(url, tok)  # joy bo'shadi
    assert (await recv(again))["type"] == "hello"


async def test_gateway_ingest_reaches_websocket_end_to_end(client, seed, session_factory, srv):
    """Qurilma paketi -> ingest -> bus -> WebSocket klient."""
    from gps_gateway.protocols.base import Position
    url, bus = srv
    ids = await _fleet(session_factory, seed)
    async with session_factory() as s:
        d = Device(organization_id=seed["org_a"], imei="777", vehicle_id=ids["NODEV"])
        s.add(d)
        await s.commit()
    ws = await open_ws(url, await token(client))
    await recv(ws), await recv(ws)
    svc = IngestService(session_factory, bus)
    info, _ = await svc.authenticate("777", "teltonika")
    pos = Position(gps_time=datetime.now(timezone.utc) - timedelta(seconds=5), lat=41.31, lon=69.27, speed_kmh=45.0,
                   heading=180.0, satellites=9, ignition=True)
    assert await svc.handle_positions(info, [pos]) == (1, "ok")
    msg = await recv(ws)
    assert msg["type"] == "position" and msg["vehicle_id"] == str(ids["NODEV"])
    assert (msg["lat"], msg["lon"], msg["speed_kmh"], msg["heading"], msg["ignition"]) == (41.31, 69.27, 45.0, 180.0, True)
    # va endi snapshot ham o'zgargan
    h = await auth_header(client, "viewer_a@x.uz")
    snap = {v["plate_number"]: v for v in (await client.get("/api/v1/live/vehicles", headers=h)).json()["vehicles"]}
    assert snap["NODEV"]["status"] == "online" and snap["NODEV"]["moving"] and snap["NODEV"]["heading"] == 180.0
    await ws.close()


def test_memory_bus_unsubscribes_on_close():
    async def run():
        bus = MemoryBus()
        gen = bus.subscribe("o")
        t = asyncio.create_task(gen.__anext__())
        await asyncio.sleep(0)
        await bus.publish("o", {"a": 1})
        assert await t == {"a": 1}
        await gen.aclose()
        assert not bus.subs["o"]
    asyncio.run(run())


async def test_ws_closes_when_role_changes_so_client_reconnects_with_fresh_rights(client, seed, srv):
    url, _ = srv
    ws = await open_ws(url, await token(client))
    await recv(ws), await recv(ws)
    ha = await auth_header(client, "admin_a@x.uz")
    r = await client.patch(f"/api/v1/users/{seed['viewer_a']}", headers=ha, json={"role_code": "dispatcher"})
    assert r.status_code == 200
    assert await closed_code(ws, 3) == 4401


async def test_memory_bus_slow_subscriber_does_not_block_or_raise():
    from services.live import MemoryBus
    bus = MemoryBus()
    q = asyncio.Queue(maxsize=3)
    bus.subs["o"] = {q}
    for i in range(10):
        await bus.publish("o", {"n": i})                 # QueueFull ko'tarilmasligi kerak
    got = [q.get_nowait()["n"] for _ in range(q.qsize())]
    assert got == [7, 8, 9]                              # eng yangilari qoladi
