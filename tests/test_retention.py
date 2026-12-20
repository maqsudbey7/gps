from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select

from models import RawPacket
from services import retention as r


def test_partition_statements_cover_current_and_ahead_with_exact_bounds():
    s = r.partition_statements(date(2026, 11, 20), 3)
    assert len(s) == 4
    assert "gps_points_2026_11 PARTITION OF gps_points FOR VALUES FROM ('2026-11-01') TO ('2026-12-01')" in s[0]
    assert "gps_points_2027_02" in s[3] and "FROM ('2027-02-01') TO ('2027-03-01')" in s[3]      # yil almashishi
    assert all(x.startswith("CREATE TABLE IF NOT EXISTS") for x in s)


def test_month_math_year_boundary():
    assert r.month_start(date(2026, 12, 31), 1) == date(2027, 1, 1) and r.month_start(date(2026, 1, 15), -1) == date(2025, 12, 1)


def test_partitions_to_drop_only_fully_expired_known_names_and_off_by_default():
    names = ["gps_points_default", "gps_points_2025_01", "gps_points_2025_12", "gps_points_2026_01", "gps_points_2026_12", "gps_points_evil; DROP TABLE users"]
    today = date(2026, 12, 21)
    assert r.partitions_to_drop(names, today, 0) == []                                           # standart: o'chirmaslik
    out = r.partitions_to_drop(names, today, 365)                                                # chegara 2025-12-21
    assert out == ["gps_points_2025_01"]                                                          # 2025_12 hali to'liq eskirmagan (tugashi 2026-01-01 > chegara)
    assert "gps_points_default" not in out and not any("DROP" in n for n in out)
    assert r.partitions_to_drop(names, today, 30) == ["gps_points_2025_01", "gps_points_2025_12", "gps_points_2026_01"]


async def test_pg_only_operations_skip_on_sqlite(session_factory):
    async with session_factory() as s:
        assert await r.ensure_partitions(s) == 0 and await r.drop_old_partitions(s, keep_days=30) == []


async def test_purge_raw_packets_by_age_and_disabled_when_zero(session_factory):
    now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    async with session_factory() as s:
        s.add_all([RawPacket(imei="1", protocol="t", payload_hex="00", result="ok", received_at=now - timedelta(days=20)),
                   RawPacket(imei="2", protocol="t", payload_hex="00", result="ok", received_at=now - timedelta(days=2))])
        await s.commit()
    async with session_factory() as s:
        assert await r.purge_raw_packets(s, now, days=0) == 0
        assert await r.purge_raw_packets(s, now, days=14) == 1
        assert (await s.execute(select(func.count()).select_from(RawPacket))).scalar() == 1
        assert (await s.execute(select(RawPacket.imei))).scalar() == "2"


async def test_run_maintenance_reports_stats(session_factory):
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)
    async with session_factory() as s:
        s.add(RawPacket(imei="1", protocol="t", payload_hex="00", result="ok", received_at=now - timedelta(days=30)))
        await s.commit()
    assert await r.run_maintenance(session_factory, now) == {"partitions_created": 0, "partitions_dropped": 0, "raw_packets_deleted": 1}
