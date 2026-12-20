import math
import random
from datetime import datetime, timedelta, timezone

import pytest

from services.trip_detection import Pt, TripRules, detect, downsample, haversine_m

T0 = datetime(2026, 3, 5, 6, 0, 0, tzinfo=timezone.utc)
RULES = TripRules()
M_PER_DEG_LAT = 111_195.0


class Sim:
    """Sintetik qurilma: nuqtalarni ketma-ket qo'shadi (har 10 s da)."""

    def __init__(self, lat=41.0, lon=69.0, t=T0, dt=10):
        self.lat, self.lon, self.t, self.dt, self.pts = lat, lon, t, dt, []

    def _add(self, speed, ignition=None):
        self.pts.append(Pt(self.t, self.lat, self.lon, speed, ignition))

    def park(self, minutes, speed=0.0, jitter_m=0.0, rng=None, ign=False):
        for _ in range(int(minutes * 60 / self.dt)):
            lat = self.lat + ((rng.uniform(-1, 1) * jitter_m / M_PER_DEG_LAT) if jitter_m else 0)
            lon = self.lon + ((rng.uniform(-1, 1) * jitter_m / M_PER_DEG_LAT) if jitter_m else 0)
            self.pts.append(Pt(self.t, lat, lon, speed, ign))
            self.t += timedelta(seconds=self.dt)

    def drive(self, minutes, kmh=60.0, report_speed=True):
        for _ in range(int(minutes * 60 / self.dt)):
            self.lat += (kmh / 3.6 * self.dt) / M_PER_DEG_LAT  # shimolga
            self.pts.append(Pt(self.t, self.lat, self.lon, kmh if report_speed else None, True))
            self.t += timedelta(seconds=self.dt)

    def gap(self, minutes):
        self.t += timedelta(minutes=minutes)


def run(sim, rules=RULES, now=None):
    return detect(sim.pts, rules, now=now)


def test_single_trip_metrics():
    s = Sim()
    s.park(10)
    s.drive(10, 60)
    s.park(10)
    trips, stops = run(s)
    assert len(trips) == 1
    t = trips[0]
    assert t.distance_m == pytest.approx(10_000, rel=0.02)
    assert t.moving_s == pytest.approx(600, abs=15)
    assert t.duration_s == pytest.approx(610, abs=15)        # boshlanish = harakatdan oldingi oxirgi turgan nuqta
    assert t.max_speed_kmh == 60 and t.avg_speed_kmh == pytest.approx(60, rel=0.03)
    assert not t.in_progress and not t.incomplete and t.stops_count == 0
    assert (t.start_lat, t.end_lat) == (pytest.approx(41.0, abs=1e-3), pytest.approx(41.0 + 10_000 / M_PER_DEG_LAT, abs=1e-3))
    assert len(stops) == 2 and stops[0].duration_s >= 590 and stops[1].duration_s >= 290


def test_two_trips_split_by_long_stop():
    s = Sim()
    s.drive(5, 50)
    s.park(15)
    s.drive(5, 50)
    s.park(6)
    trips, stops = run(s)
    assert len(trips) == 2
    mid = [x for x in stops if x.arrived_at == trips[0].ended_at]
    assert len(mid) == 1 and mid[0].departed_at == trips[1].started_at
    assert mid[0].duration_s == pytest.approx(15 * 60, abs=30)


def test_short_stop_stays_inside_trip_and_is_counted_as_pause():
    s = Sim()
    s.drive(5, 50)
    s.park(2)   # svetofor: 2 daqiqa < 5
    s.drive(5, 50)
    s.park(10)
    trips, stops = run(s)
    assert len(trips) == 1 and trips[0].stops_count == 1
    assert all(st.arrived_at >= trips[0].ended_at for st in stops)  # safar ichida to'xtash yozuvi yo'q


def test_stop_threshold_uses_observed_stationary_span():
    """Chegara: birinchi va oxirgi harakatsiz nuqta orasidagi kuzatilgan vaqt >= min_stop_seconds (300 s)."""
    def total(park_min):
        s = Sim()
        s.drive(3, 50)
        s.park(park_min)
        s.drive(3, 50)
        s.park(10)
        return len(run(s)[0])
    assert total(5.2) == 2      # kuzatilgan oraliq ~310 s
    assert total(4.5) == 1      # ~260 s: safar ichidagi qisqa to'xtash
    s = Sim()
    s.drive(3, 50)
    s.park(5.2)
    s.drive(3, 50)
    s.park(10)
    exact = TripRules(min_stop_seconds=290)  # aynan kuzatilgan 290 s ham yetadi (>=)
    s2 = Sim()
    s2.drive(3, 50)
    s2.park(5)
    s2.drive(3, 50)
    s2.park(10)
    assert len(run(s2, exact)[0]) == 2


def test_gps_drift_while_parked_makes_no_trip():
    rng = random.Random(1)
    s = Sim()
    s.park(60, speed=0.0, jitter_m=8, rng=rng)
    trips, stops = run(s)
    assert trips == [] and len(stops) == 1 and stops[0].departed_at is None  # hali turibdi


def test_strong_drift_without_reported_speed_still_no_trip():
    """Tezlik yo'q (hisoblanadi): 25 m tebranish ~9 km/soat ko'rinadi, lekin haqiqiy safar emas."""
    rng = random.Random(2)
    s = Sim()
    for _ in range(90):
        s.pts.append(Pt(s.t, 41.0 + rng.uniform(-1, 1) * 25 / M_PER_DEG_LAT, 69.0 + rng.uniform(-1, 1) * 25 / M_PER_DEG_LAT, None))
        s.t += timedelta(seconds=10)
    assert run(s)[0] == []


def test_data_gap_splits_trip_and_adds_no_distance():
    s = Sim()
    s.drive(5, 60)
    s.gap(60)               # 1 soat aloqa yo'q (tunnel/o'chirilgan qurilma)
    s.lat += 50_000 / M_PER_DEG_LAT  # shu vaqt ichida 50 km siljigan
    s.drive(5, 60)
    s.park(6)
    trips, _ = run(s)
    assert len(trips) == 2 and trips[0].incomplete and not trips[1].incomplete
    assert sum(t.distance_m for t in trips) == pytest.approx(10_000, rel=0.05)  # 50 km "sakrash" hisoblanmadi


def test_single_outlier_jump_does_not_inflate_distance_or_split_trip():
    s = Sim()
    s.drive(5, 60)
    s.pts.append(Pt(s.t, s.lat + 0.5, s.lon, 60.0))    # 55 km narida bitta noto'g'ri nuqta
    s.t += timedelta(seconds=10)
    s.drive(5, 60)
    s.park(6)
    trips, _ = run(s)
    assert len(trips) == 1
    assert trips[0].distance_m == pytest.approx(10_000, rel=0.06)


def test_tiny_movement_is_dropped_and_surrounding_stop_is_merged():
    s = Sim()
    s.park(10)
    s.drive(0.5, 20)        # ~170 m < 300 m
    s.park(10)
    trips, stops = run(s)
    assert trips == [] and len(stops) == 1 and stops[0].duration_s >= 20 * 60 - 40


def test_in_progress_rules():
    s = Sim()
    s.park(5)
    s.drive(5, 60)
    last = s.pts[-1].t
    assert run(s, now=last + timedelta(seconds=20))[0][0].in_progress is True      # hozir yuryapti
    assert run(s, now=last + timedelta(minutes=20))[0][0].in_progress is False      # ma'lumot eskirgan
    s.park(2)
    assert run(s, now=s.pts[-1].t + timedelta(seconds=5))[0][0].in_progress is True  # to'xtash tasdiqlanmagan
    s.park(6)
    assert run(s, now=s.pts[-1].t + timedelta(seconds=5))[0][0].in_progress is False  # 5+ daqiqa turdi
    assert run(s)[0][0].in_progress is False                                         # now berilmasa hech qachon


def test_ongoing_stop_has_no_departure():
    s = Sim()
    s.drive(5, 60)
    s.park(20)
    _, stops = run(s)
    assert stops[-1].departed_at is None and stops[-1].duration_s >= 19 * 60


def test_trip_starting_at_first_point_and_none_speed_computed_from_positions():
    s = Sim()
    s.drive(8, 60, report_speed=False)
    s.park(6)
    trips, _ = run(s)
    assert len(trips) == 1 and trips[0].first_idx == 0
    assert trips[0].distance_m == pytest.approx(8000, rel=0.03)
    assert trips[0].max_speed_kmh == pytest.approx(60, rel=0.05)  # hisoblangan tezlik


def test_unsorted_and_duplicate_input():
    s = Sim()
    s.park(6)
    s.drive(5, 60)
    s.park(6)
    pts = s.pts + s.pts[10:20]            # takrorlar
    random.Random(3).shuffle(pts)
    a, _ = detect(pts, RULES)
    b, _ = run(s)
    assert len(a) == 1 and a[0].distance_m == pytest.approx(b[0].distance_m)


def test_degenerate_inputs():
    assert detect([], RULES) == ([], [])
    one = [Pt(T0, 41, 69, 0.0)]
    assert detect(one, RULES) == ([], [])
    s = Sim()
    s.park(2)
    assert detect(s.pts, RULES) == ([], [])  # 2 daqiqa: to'xtash ham emas


def test_rules_are_configurable_and_hashed():
    s = Sim()
    s.drive(3, 50)
    s.park(3)
    s.drive(3, 50)
    s.park(10)
    assert len(run(s)[0]) == 1
    strict = TripRules(min_stop_seconds=120)
    assert len(run(s, strict)[0]) == 2
    assert RULES.hash() != strict.hash() and RULES.hash() == TripRules().hash()
    assert len(run(s, TripRules(moving_speed_kmh=80))[0]) == 0  # hamma 50 km/soat "harakat" emas


def test_ignition_summarised_for_stops():
    s = Sim()
    s.drive(5, 60)
    s.park(10, ign=True)       # to'xtadi, lekin dvigatel ishlayapti (salt yurish)
    s.drive(5, 60)
    s.park(10, ign=False)
    _, stops = run(s)
    assert [x.ignition_on for x in stops][:2] == [True, False] or [x.ignition_on for x in stops] == [True, False]


# ---------- soddalashtirish ----------
def test_downsample_small_input_untouched_and_endpoints_kept():
    pts = [(41.0 + i * 1e-4, 69.0) for i in range(50)]
    assert downsample(pts, 100) == list(range(50))
    idx = downsample(pts, 10)
    assert idx[0] == 0 and idx[-1] == 49 and len(idx) <= 10


def test_downsample_straight_line_collapses_but_keeps_corner():
    line = [(41.0 + i * 1e-4, 69.0) for i in range(1000)]
    corner = line + [(41.0 + 999e-4, 69.0 + i * 1e-4) for i in range(1, 1000)]
    idx = downsample(corner, 50)
    assert len(idx) <= 50 and 999 in idx  # burchak saqlandi
    assert len(downsample(line, 50)) == 2


def test_downsample_noisy_track_respects_limit():
    rng = random.Random(5)
    pts = [(41.0 + math.sin(i / 50) * 0.01 + rng.uniform(-3e-5, 3e-5), 69.0 + i * 1e-5) for i in range(5000)]
    idx = downsample(pts, 300)
    assert len(idx) <= 300 and idx[0] == 0 and idx[-1] == 4999 and idx == sorted(set(idx))


def test_haversine_sanity():
    assert haversine_m(41.0, 69.0, 41.0, 69.0) == 0
    assert haversine_m(41.0, 69.0, 42.0, 69.0) == pytest.approx(111_195, rel=0.001)
