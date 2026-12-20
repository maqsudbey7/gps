import random
from datetime import datetime, timedelta, timezone

import pytest

from services.geofence_engine import FenceState, in_schedule, step
from services.geometry import (dist_to_polygon_edge_m, haversine_m, point_in_polygon, polygon_area_m2,
                               polygon_self_intersects, signed_distance_m)

T0 = datetime(2026, 3, 5, 6, 0, tzinfo=timezone.utc)
M = 111_195.0
SQUARE = [[41.0, 69.0], [41.0, 69.01], [41.01, 69.01], [41.01, 69.0]]   # ~840 m x 1110 m


def run(dists, h=20, n=2, start_inside=None):
    """dists: chegaragacha masofalar (m); manfiy=ichkarida. Hodisalar ro'yxatini qaytaradi."""
    st, events = None, []
    for i, d in enumerate(dists):
        st, tr = step(st, T0 + timedelta(seconds=10 * i), 41.0 + i * 1e-5, 69.0, d, h, n)
        if tr:
            events.append((tr.kind, int((tr.at - T0).total_seconds() // 10), tr.duration_s))  # hodisa vaqti indeksi
    return events, st


# ---------- geometriya ----------
def test_point_in_polygon_and_signed_distance():
    assert point_in_polygon(41.005, 69.005, SQUARE) and not point_in_polygon(41.02, 69.005, SQUARE)
    assert signed_distance_m("polygon", 41.005, 69.005, polygon=SQUARE) < -400
    assert signed_distance_m("polygon", 41.02, 69.005, polygon=SQUARE) == pytest.approx(0.01 * M, rel=0.01)
    c = (41.0, 69.0)
    assert signed_distance_m("circle", 41.0, 69.0, center=c, radius_m=500) == pytest.approx(-500)
    assert signed_distance_m("circle", 41.0 + 600 / M, 69.0, center=c, radius_m=500) == pytest.approx(100, abs=1)


def test_dist_to_edge_and_concave_polygon():
    assert dist_to_polygon_edge_m(41.005, 69.0, SQUARE) < 1
    L = [[41.0, 69.0], [41.0, 69.02], [41.01, 69.02], [41.01, 69.01], [41.02, 69.01], [41.02, 69.0]]  # L shakl
    assert point_in_polygon(41.005, 69.015, L) and point_in_polygon(41.015, 69.005, L)
    assert not point_in_polygon(41.015, 69.015, L)   # L ning "kesilgan" burchagi


def test_polygon_validation_helpers():
    assert not polygon_self_intersects(SQUARE)
    assert polygon_self_intersects([[41.0, 69.0], [41.01, 69.01], [41.01, 69.0], [41.0, 69.01]])  # "ko'rpa" (kesishuvchi)
    assert polygon_area_m2(SQUARE) == pytest.approx(0.01 * M * 0.01 * M * 0.7547, rel=0.02)  # cos(41°)
    assert polygon_area_m2([[41, 69], [41.001, 69.001], [41.002, 69.002]]) < 1  # kollinear = 0 yuza


# ---------- holat mashinasi ----------
def test_first_point_sets_state_without_event():
    ev, st = run([-100])
    assert ev == [] and st.inside is True
    assert run([100])[0] == [] and run([100])[1].inside is False


def test_enter_needs_confirmation_and_reports_first_confirming_point():
    ev, st = run([100, 100, -50, -50, -50])
    assert ev == [("enter", 2, None)] and st.inside


def test_single_gps_glitch_inside_does_not_trigger():
    assert run([100, 100, -50, 100, 100])[0] == []                  # bitta nuqta ichkariga "sakradi"
    assert run([-100, -100, 80, -100, -100])[0] == []               # ichkarida bitta nuqta tashqariga


def test_hysteresis_band_prevents_flapping_on_the_boundary():
    # chegara atrofida +-10 m tebranish (h=20): hech qachon ishonchli o'tmaydi
    rnd = random.Random(1)
    d = [rnd.uniform(-10, 10) for _ in range(200)]
    ev, _ = run([-100] + d)
    assert ev == []
    # hysteresis=0 bo'lsa, xuddi shu tebranish ko'p yolg'on hodisa beradi (gisterezisning foydasi)
    ev0, _ = run([-100] + d, h=0, n=1)
    assert len(ev0) > 20


def test_ambiguous_point_cancels_pending_transition():
    assert run([100, -50, 5, -50])[0] == []     # tasdiqlash 1 ta, noaniq nuqta uzdi, yana 1 ta
    assert run([100, -50, 5, -50, -50])[0] == [("enter", 3, None)]


def test_exit_duration_is_time_inside():
    ev, _ = run([100, -50, -50, -50, -50, -50, 60, 60])
    assert [e[0] for e in ev] == ["enter", "exit"]
    assert ev[1][2] == (6 - 1) * 10     # ichkariga tasdiqlangan nuqtadan (1) tashqariga tasdiqlangan nuqtagacha (6)


def test_multiple_visits():
    ev, _ = run([100, -50, -50, 60, 60, -50, -50, 60, 60])
    assert [e[0] for e in ev] == ["enter", "exit", "enter", "exit"]


def test_late_or_duplicate_timestamps_ignored():
    st, _ = step(None, T0, 41, 69, 100, 20, 2)
    st, tr = step(st, T0 + timedelta(seconds=20), 41, 69, -50, 20, 2)
    st, tr = step(st, T0 + timedelta(seconds=10), 41, 69, -50, 20, 2)     # kech
    assert tr is None and st.pending_count == 1
    st, tr = step(st, T0 + timedelta(seconds=20), 41, 69, -50, 20, 2)     # takror vaqt
    assert tr is None and st.pending_count == 1
    st, tr = step(st, T0 + timedelta(seconds=30), 41, 69, -50, 20, 2)
    assert tr and tr.kind == "enter" and tr.at == T0 + timedelta(seconds=20)


def test_confirm_points_one_is_immediate():
    assert run([100, -50], n=1)[0] == [("enter", 1, None)]


# ---------- jadval ----------
def local(y, m, d, hh, mm):   # 2026-03-05 payshanba (weekday=3)
    return datetime(y, m, d, hh, mm)


def test_schedule_rules():
    assert in_schedule(None, local(2026, 3, 5, 3, 0))
    sch = {"days": [0, 1, 2, 3, 4], "from": "08:00", "to": "18:00"}
    assert in_schedule(sch, local(2026, 3, 5, 12, 0))          # payshanba kunduzi
    assert not in_schedule(sch, local(2026, 3, 5, 19, 0))
    assert not in_schedule(sch, local(2026, 3, 7, 12, 0))      # shanba
    night = {"days": [3], "from": "22:00", "to": "06:00"}      # payshanba kechasi
    assert in_schedule(night, local(2026, 3, 5, 23, 0))
    assert in_schedule(night, local(2026, 3, 6, 5, 0))         # juma erta tongi hali payshanba smenasi
    assert not in_schedule(night, local(2026, 3, 5, 5, 0))     # payshanba erta tongi chaqshanba smenasiga tegishli
    assert not in_schedule(night, local(2026, 3, 5, 12, 0))
