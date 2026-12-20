import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from gps_gateway.ingest import IngestService
from gps_gateway.protocols.concox import ConcoxAdapter, build_frame
from gps_gateway.protocols.teltonika import TeltonikaAdapter
from gps_gateway.server import AbuseGuard, GatewayServer, RateLimiter
from models import Device, GpsPoint, Organization, RawPacket
from tests.helpers.packets import c_location, c_login, t_login, t_packet, t_record

IMEI = "356938035643809"
OTHER = "490154203237518"
NOW = datetime.now(timezone.utc)
T = NOW - timedelta(minutes=30)


async def rd(reader, n, timeout=2.0):
    return await asyncio.wait_for(reader.readexactly(n), timeout)


async def closed(reader, timeout=2.0) -> bool:
    try:
        return await asyncio.wait_for(reader.read(1), timeout) == b""
    except (ConnectionError, asyncio.IncompleteReadError):
        return True


@pytest.fixture
async def world(session_factory):
    async with session_factory() as s:
        org = Organization(name="A")
        s.add(org)
        await s.flush()
        s.add_all([Device(organization_id=org.id, imei=IMEI, protocol="teltonika"),
                   Device(organization_id=org.id, imei=OTHER, protocol="concox")])
        await s.commit()
    ingest = IngestService(session_factory, None, raw_log="all")
    servers = []

    async def start(adapter, **kw):
        srv = GatewayServer(adapter, ingest, **kw)
        port = await srv.start("127.0.0.1", 0)
        servers.append(srv)
        return srv, port

    yield start, ingest, session_factory
    for s in servers:
        await s.stop()


async def rows(sf, model):
    async with sf() as s:
        return (await s.execute(select(model))).scalars().all()


async def test_teltonika_full_flow_and_ack_counts(world):
    start, _, sf = world
    _, port = await start(TeltonikaAdapter())
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(t_login(IMEI))
    assert await rd(r, 1) == b"\x01"
    recs = [t_record(T + timedelta(seconds=i), 40.1 + i / 1e4, 65.3, io1={239: 1}) for i in range(2)]
    w.write(t_packet(recs))
    assert await rd(r, 4) == b"\x00\x00\x00\x02"
    pts = await rows(sf, GpsPoint)
    assert len(pts) == 2 and all(p.ignition is True for p in pts)
    async with sf() as s:
        d = (await s.execute(select(Device).where(Device.imei == IMEI))).scalar_one()
    assert d.last_seen_at is not None and d.last_lat == pytest.approx(40.1001)
    # qayta yuborilgan paket: ACK bor, ammo dublikat saqlanmaydi
    w.write(t_packet(recs))
    assert await rd(r, 4) == b"\x00\x00\x00\x02"
    assert len(await rows(sf, GpsPoint)) == 2
    results = sorted(p.result for p in await rows(sf, RawPacket))
    assert results == ["duplicate", "ok"]
    w.close()


async def test_teltonika_bad_crc_is_nacked_and_connection_survives(world):
    start, _, sf = world
    _, port = await start(TeltonikaAdapter())
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(t_login(IMEI))
    await rd(r, 1)
    bad = bytearray(t_packet([t_record(T, 40.0, 65.0)]))
    bad[-1] ^= 0xFF
    w.write(bytes(bad))
    assert await rd(r, 4) == b"\x00\x00\x00\x00"
    w.write(t_packet([t_record(T, 40.0, 65.0)]))
    assert await rd(r, 4) == b"\x00\x00\x00\x01"
    assert len(await rows(sf, GpsPoint)) == 1
    assert "checksum_fail" in [p.result for p in await rows(sf, RawPacket)]
    w.close()


async def test_unknown_imei_rejected_closed_and_logged(world):
    start, _, sf = world
    _, port = await start(TeltonikaAdapter())
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(t_login("999999999999999"))
    assert await rd(r, 1) == b"\x00"
    assert await closed(r)
    assert [p.result for p in await rows(sf, RawPacket)] == ["unknown_device"]


async def test_protocol_mismatch_rejected(world):
    start, _, _ = world
    _, port = await start(ConcoxAdapter())
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(c_login(IMEI))  # IMEI teltonika qurilmasiga tegishli
    assert await closed(r)


async def test_garbage_before_login_closes_connection(world):
    start, _, _ = world
    _, port = await start(TeltonikaAdapter())
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
    assert await rd(r, 1) == b"\x00"
    assert await closed(r)


async def test_positions_without_login_close_connection(world):
    start, _, sf = world
    _, port = await start(ConcoxAdapter())
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(c_location(T, 41.0, 69.0))
    assert await closed(r)
    assert await rows(sf, GpsPoint) == []


async def test_idle_connection_times_out(world):
    start, _, _ = world
    _, port = await start(TeltonikaAdapter(), idle_timeout=0.3)
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(t_login(IMEI))
    await rd(r, 1)
    assert await closed(r, timeout=3)


async def test_reconnect_replaces_old_connection(world):
    start, _, _ = world
    srv, port = await start(TeltonikaAdapter())
    r1, w1 = await asyncio.open_connection("127.0.0.1", port)
    w1.write(t_login(IMEI))
    await rd(r1, 1)
    r2, w2 = await asyncio.open_connection("127.0.0.1", port)
    w2.write(t_login(IMEI))
    assert await rd(r2, 1) == b"\x01"
    assert await closed(r1)  # eskisi yopildi
    w2.write(t_packet([t_record(T, 40.0, 65.0)]))
    assert await rd(r2, 4) == b"\x00\x00\x00\x01"  # yangisi ishlayapti
    assert list(srv.connections) == [IMEI]


async def test_repeated_unknown_logins_block_the_ip(world):
    start, _, _ = world
    guard = AbuseGuard(max_failures=3, block_seconds=600)
    _, port = await start(TeltonikaAdapter(), guard=guard)
    for i in range(3):
        r, w = await asyncio.open_connection("127.0.0.1", port)
        w.write(t_login(f"99999999999999{i}"))
        await rd(r, 1)
    assert guard.is_blocked("127.0.0.1")
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(t_login(IMEI))  # to'g'ri IMEI ham endi o'tmaydi
    assert await closed(r)


async def test_frame_rate_limit_disconnects_flooder(world):
    start, _, _ = world
    _, port = await start(ConcoxAdapter(), max_frames_per_s=5)
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(c_login(OTHER))
    await rd(r, 10)
    w.write(b"".join(build_frame(0x13, b"\x00" * 5, i) for i in range(50)))
    seen = 0
    try:
        while True:
            chunk = await asyncio.wait_for(r.read(1024), 2)
            if not chunk:
                break
            seen += len(chunk)
    except (ConnectionError, asyncio.TimeoutError):
        pass
    assert 0 < seen < 50 * 10  # hammasiga javob berilmadi: ulanish uzildi


async def test_concox_full_flow(world):
    start, _, sf = world
    _, port = await start(ConcoxAdapter())
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(c_login(OTHER, serial=7))
    assert await rd(r, 10) == build_frame(0x01, b"", 7)
    w.write(c_location(T, 41.3, 69.2, serial=8))
    w.write(build_frame(0x13, b"\x40\x04\x03\x00\x01", 9))
    assert await rd(r, 10) == build_frame(0x13, b"", 9)  # faqat heartbeat'ga javob
    pts = await rows(sf, GpsPoint)
    assert len(pts) == 1 and pts[0].lat == pytest.approx(41.3, abs=1e-5)
    w.close()


async def test_db_outage_gives_zero_ack_and_device_can_resend(world):
    start, ingest, sf = world
    _, port = await start(TeltonikaAdapter())
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(t_login(IMEI))
    await rd(r, 1)
    real = ingest.sf

    def broken():
        raise RuntimeError("db down")
    ingest.sf = broken
    pkt = t_packet([t_record(T, 40.0, 65.0)])
    w.write(pkt)
    assert await rd(r, 4) == b"\x00\x00\x00\x00"
    ingest.sf = real
    w.write(pkt)  # qurilma bufer'dan qayta yuboradi
    assert await rd(r, 4) == b"\x00\x00\x00\x01"
    assert len(await rows(sf, GpsPoint)) == 1


async def test_rapid_reconnect_storm(world):
    start, _, sf = world
    _, port = await start(TeltonikaAdapter())

    async def one(i):
        r, w = await asyncio.open_connection("127.0.0.1", port)
        w.write(t_login(IMEI))
        await rd(r, 1)
        w.write(t_packet([t_record(T + timedelta(seconds=i), 40.0, 65.0)]))
        ack = await rd(r, 4)
        w.close()
        return ack

    # Bir IMEI dan ketma-ket 10 ta ulanish (qayta ulanish bo'roni)
    for i in range(10):
        assert await one(i) == b"\x00\x00\x00\x01"
    assert len(await rows(sf, GpsPoint)) == 10


# ---------- birlik testlar ----------
def test_abuse_guard_expires_block():
    now = [0.0]
    g = AbuseGuard(2, 60, clock=lambda: now[0])
    g.failure("1.1.1.1")
    assert not g.is_blocked("1.1.1.1")
    g.failure("1.1.1.1")
    assert g.is_blocked("1.1.1.1") and not g.is_blocked("2.2.2.2")
    now[0] = 61
    assert not g.is_blocked("1.1.1.1")
    g.failure("1.1.1.1")
    g.success("1.1.1.1")  # muvaffaqiyatli kirish hisobni nolga tushiradi
    g.failure("1.1.1.1")
    assert not g.is_blocked("1.1.1.1")


def test_rate_limiter_refills():
    now = [0.0]
    rl = RateLimiter(2, clock=lambda: now[0])
    assert rl.allow() and rl.allow() and not rl.allow()
    now[0] = 1.0
    assert rl.allow()


async def test_connection_limits_total_and_per_ip_and_counters_released(world):
    start, _, _ = world
    srv, port = await start(TeltonikaAdapter(), max_connections=2, max_per_ip=2, login_timeout=5)
    c1 = await asyncio.open_connection("127.0.0.1", port)
    c2 = await asyncio.open_connection("127.0.0.1", port)
    await asyncio.sleep(0.1)
    r3, w3 = await asyncio.open_connection("127.0.0.1", port)
    assert await closed(r3) and srv.stats["rejected_limit"] == 1                   # 3-ulanish limitdan oshdi
    for r, w in (c1, c2):
        w.close()
    await asyncio.sleep(0.3)
    assert srv.active == 0 and srv.per_ip == {}                                     # hisoblagichlar bo'shatildi
    r4, w4 = await asyncio.open_connection("127.0.0.1", port)
    w4.write(t_login(IMEI))
    assert await rd(r4, 1) == b"\x01"                                               # yana ulanish mumkin
    w4.close()


async def test_unauthenticated_connection_is_dropped_after_login_timeout_but_authenticated_is_not(world):
    start, _, _ = world
    srv, port = await start(TeltonikaAdapter(), idle_timeout=5, login_timeout=0.4)
    r, w = await asyncio.open_connection("127.0.0.1", port)                        # hech narsa yubormaydi
    assert await closed(r, 2.0) and srv.stats["login_timeouts"] == 1
    r2, w2 = await asyncio.open_connection("127.0.0.1", port)
    w2.write(t_login(IMEI))
    assert await rd(r2, 1) == b"\x01"
    await asyncio.sleep(0.8)                                                        # login'dan keyin login_timeout qo'llanmaydi
    w2.write(t_packet([t_record(T, 41.3, 69.2)]))
    assert int.from_bytes(await rd(r2, 4), "big") == 1
    w2.close()
