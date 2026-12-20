from datetime import datetime, timedelta, timezone

from services.device_status import classify

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def test_never_seen_is_offline():
    assert classify(None, NOW) == "offline"


def test_fresh_online():
    assert classify(NOW - timedelta(minutes=1), NOW) == "online"


def test_old_is_stale_not_online():
    assert classify(NOW - timedelta(minutes=10), NOW) == "stale"


def test_very_old_offline():
    assert classify(NOW - timedelta(hours=2), NOW) == "offline"


def test_future_timestamp_not_online():
    assert classify(NOW + timedelta(hours=1), NOW) == "stale"


def test_small_clock_skew_ahead_is_still_online():
    from services.device_status import live_status
    assert classify(NOW + timedelta(seconds=30), NOW) == "online"  # qurilma soati 30 s oldinda
    assert classify(NOW + timedelta(minutes=4), NOW) == "online"
    assert classify(NOW + timedelta(minutes=6), NOW) == "stale"
    assert live_status(NOW, NOW + timedelta(seconds=20), NOW) == "online"
