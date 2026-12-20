from datetime import timedelta

import pytest
from sqlalchemy import func, select

from gps_gateway.ingest import IngestService, haversine_km, validate
from gps_gateway.protocols.base import Position
from models import Device, GpsPoint, Organization, RawPacket, Vehicle
from tests.helpers.packets import utc

NOW = utc(2026, 3, 5, 12, 0, 0)
IMEI = "356938035643809"


def P(minutes=0, lat=40.1, lon=65.3, **kw) -> Position:
    return Position(gps_time=utc(2026, 3, 5, 10, 0, 0) + timedelta(minutes=minutes), lat=lat, lon=lon,
                    speed_kmh=kw.pop("speed_kmh", 30.0), heading=90.0, satellites=8, **kw)


class Pub:
    def __init__(self, fail=False):
        self.msgs, self.fail = [], fail

    async def publish(self, org_id, payload):
        if self.fail:
            raise ConnectionError("redis down")
        self.msgs.append((org_id, payload))


@pytest.fixture
async def env(session_factory):
    async with session_factory() as s:
        org = Organization(name="A")
        s.add(org)
        await s.flush()
        v = Vehicle(organization_id=org.id, plate_number="80A123BC")
        s.add(v)
        await s.flush()
        d = Device(organization_id=org.id, imei=IMEI, protocol="teltonika", vehicle_id=v.id)
        s.add(d)
        await s.commit()
        ids = (org.id, d.id, v.id)
    pub = Pub()
    svc = IngestService(session_factory, pub, clock=lambda: NOW, raw_log="all")
    info, _ = await svc.authenticate(IMEI, "teltonika")
    return svc, info, pub, ids, session_factory


async def count_points(sf):
    async with sf() as s:
        return (await s.execute(select(func.count()).select_from(GpsPoint))).scalar_one()


# ---------- validate() ----------
@pytest.mark.parametrize("kw,reason", [
    (dict(lat=91.0), "bad_coordinates"), (dict(lat=-90.5), "bad_coordinates"), (dict(lon=180.1), "bad_coordinates"),
    (dict(lon=float("nan")), "bad_coordinates"), (dict(lat=float("inf")), "bad_coordinates"),
    (dict(speed_kmh=401.0), "bad_speed"), (dict(speed_kmh=-1.0), "bad_speed"),
    (dict(has_fix=False), "no_fix"),
])
def test_validate_rejects(kw, reason):
    assert validate(P(**kw), NOW) == reason


def test_validate_time_rules():
    assert validate(P(), NOW) is None
    assert validate(Position(gps_time=NOW + timedelta(minutes=6), lat=1, lon=1), NOW) == "future_time"
    assert validate(Position(gps_time=NOW + timedelta(minutes=4), lat=1, lon=1), NOW) is None
    assert validate(Position(gps_time=utc(1970, 1, 1), lat=1, lon=1), NOW) == "bad_time"
    assert validate(P(lat=90.0, lon=-180.0), NOW) is None  # chegara qiymatlari yaroqli


def test_haversine_known_distance():
    # Toshkent -> Samarqand ~ 270 km
    assert haversine_km(41.2995, 69.2401, 39.6270, 66.9750) == pytest.approx(270, rel=0.03)


# ---------- autentifikatsiya ----------
async def test_authentication_rules(session_factory, env):
    svc, info, _, (org, did, vid), sf = env
    assert info.imei == IMEI
    assert (await svc.authenticate("999999999999999", "teltonika"))[1] == "unknown_device"
    assert (await svc.authenticate(IMEI, "concox"))[1] == "protocol_mismatch"
    async with sf() as s:
        (await s.get(Device, did)).status = "inactive"
        await s.commit()
    assert (await svc.authenticate(IMEI, "teltonika"))[1] == "device_disabled"
    async with sf() as s:
        d = await s.get(Device, did)
        d.status = "active"
        d.archived_at = NOW
        await s.commit()
    assert (await svc.authenticate(IMEI, "teltonika"))[1] == "device_disabled"


async def test_device_without_protocol_accepts_any_adapter(env):
    svc, info, _, (_, did, _), sf = env
    async with sf() as s:
        (await s.get(Device, did)).protocol = None
        await s.commit()
    assert (await svc.authenticate(IMEI, "concox"))[1] == "ok"


# ---------- saqlash ----------
async def test_stores_points_with_org_vehicle_and_updates_last_position_and_publishes(env):
    svc, info, pub, (org, did, vid), sf = env
    ack, result = await svc.handle_positions(info, [P(0), P(1, lat=40.2), P(2, lat=40.3)])
    assert (ack, result) == (3, "ok")
    async with sf() as s:
        pts = (await s.execute(select(GpsPoint).order_by(GpsPoint.gps_time))).scalars().all()
        d = await s.get(Device, did)
    assert len(pts) == 3 and all(p.organization_id == org and p.vehicle_id == vid for p in pts)
    assert d.last_lat == 40.3 and d.last_seen_at is not None and d.last_speed_kmh == 30.0
    assert len(pub.msgs) == 1 and pub.msgs[0][0] == str(org) and pub.msgs[0][1]["lat"] == 40.3


async def test_duplicates_are_acked_but_stored_once(env):
    svc, info, pub, _, sf = env
    assert await svc.handle_positions(info, [P(0)]) == (1, "ok")
    assert await svc.handle_positions(info, [P(0)]) == (1, "duplicate")  # qayta yuborildi (ACK yo'qolgan holat)
    assert await count_points(sf) == 1
    assert len(pub.msgs) == 1  # dublikat qayta publish qilinmaydi
    assert await svc.handle_positions(info, [P(5), P(5)]) == (2, "ok")  # paket ichidagi takror
    assert await count_points(sf) == 2


async def test_late_packet_is_stored_but_does_not_move_last_position(env):
    svc, info, pub, (_, did, _), sf = env
    await svc.handle_positions(info, [P(10, lat=41.0)])
    ack, result = await svc.handle_positions(info, [P(2, lat=40.0)])  # 8 daqiqa kech
    assert (ack, result) == (1, "late")
    async with sf() as s:
        d = await s.get(Device, did)
        late = (await s.execute(select(GpsPoint).where(GpsPoint.lat == 40.0))).scalar_one()
    assert d.last_lat == 41.0 and late.sensors["late"] is True
    assert len(pub.msgs) == 1  # kech paket jonli xaritani orqaga qaytarmaydi


async def test_out_of_order_batch_is_sorted_and_latest_wins(env):
    svc, info, _, (_, did, _), sf = env
    await svc.handle_positions(info, [P(5, lat=40.5), P(1, lat=40.1), P(3, lat=40.3)])
    async with sf() as s:
        assert (await s.get(Device, did)).last_lat == 40.5
    assert await count_points(sf) == 3


async def test_invalid_records_rejected_but_acked_and_valid_ones_kept(env):
    svc, info, _, _, sf = env
    batch = [P(0), P(1, lat=95.0), P(2, has_fix=False), Position(gps_time=NOW + timedelta(hours=1), lat=1, lon=1), P(3, speed_kmh=900)]
    assert await svc.handle_positions(info, batch) == (5, "ok")
    assert await count_points(sf) == 1
    assert await svc.handle_positions(info, [P(9, lat=95.0)]) == (1, "invalid_data")


async def test_gps_jump_is_flagged_not_dropped(env):
    svc, info, _, _, sf = env
    await svc.handle_positions(info, [P(0, lat=41.0, lon=69.0)])
    await svc.handle_positions(info, [P(1, lat=39.0, lon=66.0)])  # ~350 km 1 daqiqada
    async with sf() as s:
        jumped = (await s.execute(select(GpsPoint).where(GpsPoint.lat == 39.0))).scalar_one()
        normal = (await s.execute(select(GpsPoint).where(GpsPoint.lat == 41.0))).scalar_one()
    assert jumped.sensors.get("suspect_jump") is True and "suspect_jump" not in normal.sensors


async def test_normal_driving_is_not_flagged(env):
    svc, info, _, _, sf = env
    await svc.handle_positions(info, [P(0, lat=41.0), P(10, lat=41.05)])  # ~5.5 km / 10 daq = 33 km/soat
    async with sf() as s:
        assert all("suspect_jump" not in (p.sensors or {}) for p in (await s.execute(select(GpsPoint))).scalars())


async def test_vehicle_id_follows_current_attachment(env):
    svc, info, _, (_, did, vid), sf = env
    await svc.handle_positions(info, [P(0)])
    async with sf() as s:
        (await s.get(Device, did)).vehicle_id = None
        await s.commit()
    await svc.handle_positions(info, [P(1)])
    async with sf() as s:
        pts = (await s.execute(select(GpsPoint).order_by(GpsPoint.gps_time))).scalars().all()
    assert pts[0].vehicle_id == vid and pts[1].vehicle_id is None


# ---------- chidamlilik ----------
async def test_db_failure_returns_zero_ack_so_device_resends(env):
    svc, info, _, _, sf = env

    class Boom:
        def __call__(self):
            raise RuntimeError("db down")

    svc.sf = Boom()
    assert await svc.handle_positions(info, [P(0)]) == (0, "db_error")


async def test_publisher_failure_does_not_break_ingestion(session_factory, env):
    _, info, _, _, sf = env
    svc = IngestService(sf, Pub(fail=True), clock=lambda: NOW)
    assert await svc.handle_positions(info, [P(0)]) == (1, "ok")
    assert await count_points(sf) == 1


async def test_race_fallback_inserts_row_by_row_and_skips_conflicts(env):
    """Poyga holati: mavjudlik tekshiruvidan keyin boshqa ulanish nuqtani yozib qo'ygan."""
    svc, info, _, (org, did, vid), sf = env
    async with sf() as s:
        s.add(GpsPoint(device_id=did, gps_time=P(0).gps_time, organization_id=org, lat=1.0, lon=1.0))
        await s.commit()
    async with sf() as s:
        d = await s.get(Device, did)
        stored, rows, dups = await svc._insert_individually(s, info, d, [P(0), P(1), P(2)], NOW)
        await s.commit()
    assert [p.gps_time for p in stored] == [P(1).gps_time, P(2).gps_time] and dups == 1 and len(rows) == 2
    assert await count_points(sf) == 3


async def test_repeated_ingest_of_same_batch_is_idempotent(env):
    svc, info, _, _, sf = env
    for _ in range(5):
        assert (await svc.handle_positions(info, [P(0), P(1)]))[0] == 2
    assert await count_points(sf) == 2


async def test_raw_packet_log_modes(env):
    svc, _, _, _, sf = env
    await svc.log_packet(IMEI, "teltonika", "1.2.3.4:5", b"\x01\x02", "ok")
    svc.raw_log = "errors"
    await svc.log_packet(IMEI, "teltonika", "1.2.3.4:5", b"\x03", "ok")
    await svc.log_packet(IMEI, "teltonika", "1.2.3.4:5", b"\x04", "checksum_fail")
    async with sf() as s:
        rows = (await s.execute(select(RawPacket).order_by(RawPacket.id))).scalars().all()
    assert [(r.payload_hex, r.result) for r in rows] == [("0102", "ok"), ("04", "checksum_fail")]


async def test_heartbeat_updates_last_seen(env):
    svc, info, _, (_, did, _), sf = env
    await svc.touch(info)
    async with sf() as s:
        assert (await s.get(Device, did)).last_seen_at is not None


async def test_buffered_raw_log_is_written_in_batches_and_does_not_block(session_factory, env):
    svc = IngestService(session_factory, raw_log="all", buffered_log=True)
    for i in range(25):
        await svc.log_packet(IMEI, "teltonika", "1.2.3.4", bytes([i]), "ok")
    async with session_factory() as s:
        assert (await s.execute(select(func.count()).select_from(RawPacket))).scalar() == 0     # hali yozilmagan: javobni kutdirmaydi
    await svc.flush_logs()
    async with session_factory() as s:
        assert (await s.execute(select(func.count()).select_from(RawPacket))).scalar() == 25
    svc._log_task.cancel()
