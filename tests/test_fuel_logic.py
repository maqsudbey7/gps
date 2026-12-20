import random
from datetime import datetime, timedelta, timezone

import pytest

from services.fuel import FuelPoint, analyze, decimate, smooth, summarize, to_liters, validate_calibration

T0 = datetime(2026, 3, 5, 6, 0, tzinfo=timezone.utc)
TABLE = [(500.0, 0.0), (2500.0, 100.0), (4500.0, 200.0)]


def raw_for(liters: float) -> float:
    return 500 + liters / 200 * 4000


def series(levels, speed=0.0, start=T0, step=60, noise=0.0, seed=1):
    rnd = random.Random(seed)
    return [FuelPoint(start + timedelta(seconds=i * step), raw_for(l) + rnd.uniform(-noise, noise), speed) for i, l in enumerate(levels)]


# ---------- kalibrovka ----------
def test_calibration_validation():
    assert validate_calibration([[2500, 100], [500, 0], [4500, 200]], 200) == TABLE              # tartiblanadi
    assert validate_calibration([], None) == []                                                    # xom rejim
    assert validate_calibration([[4500, 0], [500, 200]], 200) == [(500.0, 200.0), (4500.0, 0.0)]  # teskari datchik (monoton kamayuvchi) ruxsat
    for bad, why in [([[1, 2]], "bitta nuqta"), ([[1, 2], [1, 3]], "xom takror"), ([[1, 0], [2, 50], [3, 20]], "monoton emas"),
                     ([[1, -5], [2, 10]], "manfiy litr"), ([[1, 5], [2, 5]], "tekis"), ([[1, "a"], [2, 3]], "matn"), ([[1, True], [2, 3]], "bool"),
                     ([[1, 2, 3], [2, 3, 4]], "uzunlik"), ([[1, 0], [2, 300]], "bak hajmidan katta"), ([[float("nan"), 1], [2, 3]], "NaN"),
                     ([[i, i] for i in range(65)], "juda ko'p nuqta")]:
        with pytest.raises(ValueError):
            validate_calibration(bad, 200)
        assert why


def test_to_liters_interpolation_and_range_rules():
    assert to_liters(500, TABLE) == 0 and to_liters(4500, TABLE) == 200 and to_liters(1500, TABLE) == pytest.approx(50)
    assert to_liters(3500, TABLE) == pytest.approx(150)
    assert to_liters(4520, TABLE) == 200 and to_liters(490, TABLE) == 0               # 2% bardoshlik ichida qirqiladi
    assert to_liters(5000, TABLE) is None and to_liters(0, TABLE) is None             # diapazondan tashqari: litr emas
    assert to_liters(None, TABLE) is None and to_liters(1000, TABLE[:1]) is None and to_liters(1000, []) is None


def test_smooth_median_removes_spikes():
    assert smooth([10, 10, 99, 10, 10], 3) == [10, 10, 10, 10, 10]
    assert smooth([1, None, 3], 3) == [1, None, 2.0]                                   # None saqlanadi, mediana mavjudlardan
    assert smooth([5, 6, 7], 1) == [5, 6, 7]


# ---------- hodisa aniqlash ----------
def run(levels, **kw):
    pts = series(levels, **{k: v for k, v in kw.items() if k in ("speed", "step", "noise")})
    ev = analyze(pts, TABLE, kw.get("window", 5), kw.get("refuel", 8), kw.get("drain", 10))
    return pts, ev


def test_refuel_and_drain_detected_while_stationary():
    pts, ev = run([60] * 10 + [75, 90, 105, 110] + [110] * 10)
    assert [e.kind for e in ev] == ["refuel"] and ev[0].liters == pytest.approx(50, abs=3) and ev[0].before == pytest.approx(60, abs=1)
    _, ev2 = run([120] * 10 + [110, 100, 95] + [95] * 10)
    assert [e.kind for e in ev2] == ["drain"] and ev2[0].liters == pytest.approx(25, abs=3)


def test_no_events_for_noise_while_driving_or_small_idle_burn_or_spike():
    rnd = random.Random(2)
    levels = [100 + rnd.uniform(-12, 12) for _ in range(60)]
    assert len({round(x, 3) for x in levels}) > 50                                               # haqiqatan tebranadi
    _, ev = run(levels, speed=60)                                                                 # harakatda to'lqinlanish
    assert ev == []
    _, ev = run([100 - i * 0.05 for i in range(120)])                                            # 2 soat bekor turib ~6 l yondi
    assert ev == []
    _, ev = run([100] * 10 + [190] + [100] * 10)                                                  # bitta noto'g'ri nuqta (spike)
    assert ev == []
    _, ev = run([100] * 20, noise=60)                                                             # xom qiymat shovqini ±60 mV (~±3 l)
    assert ev == []
    still_noisy = [100 + rnd.uniform(-12, 12) for _ in range(60)]
    _, ev = run(still_noisy, speed=0, window=9)                                                   # TURGAN joyda ham kuchli tebranish, silliqlash bilan
    assert ev == []


def test_threshold_boundaries_and_short_segments():
    _, small = run([60] * 10 + [66] * 10)                                                         # +6 l < 8 l
    assert small == []
    _, big = run([60] * 10 + [70] * 10)                                                           # +10 l >= 8 l
    assert len(big) == 1 and big[0].kind == "refuel"
    _, short = run([60, 60, 80])                                                                  # < 4 nuqta: ishonchsiz
    assert short == []
    _, strict = run([60] * 10 + [70] * 10, refuel=15)
    assert strict == []


def test_segments_split_by_movement_and_long_gaps():
    pts = series([100] * 8, speed=0) + series([100] * 5, speed=50, start=T0 + timedelta(hours=1)) + series([60] * 8, speed=0, start=T0 + timedelta(hours=2))
    ev = analyze(pts, TABLE, 3, 8, 10)
    assert ev == []                                  # harakat paytida 100 -> 60: turgan segmentlar ichida o'zgarish yo'q (yo'lda sarf)
    pts = series([100] * 8, speed=0) + series([60] * 8, speed=0, start=T0 + timedelta(hours=10))   # 10 soat uzilish
    assert analyze(pts, TABLE, 3, 8, 10) == []        # uzilish ichida nima bo'lgani noma'lum
    pts = series([100] * 8 + [60] * 8, speed=0)
    assert [e.kind for e in analyze(pts, TABLE, 3, 8, 10)] == ["drain"]


def test_uncalibrated_or_out_of_range_gives_no_levels():
    pts = series([60] * 10)
    assert analyze(pts, [], 5, 8, 10) == [] and all(p.liters is None for p in pts)
    far = [FuelPoint(T0 + timedelta(minutes=i), 9000.0, 0.0) for i in range(10)]
    assert analyze(far, TABLE, 5, 8, 10) == [] and all(p.liters is None for p in far)


# ---------- sarf ----------
def test_consumption_formula():
    pts = series([100, 100, 90, 80, 70, 60, 100, 90, 80], speed=40)           # 100 -> 80; ichida +40 quyilgan deb faraz qilamiz
    for p, v in zip(pts, [100, 100, 90, 80, 70, 60, 100, 90, 80]):
        p.liters = v
    ev = [__import__("services.fuel", fromlist=["FuelEvent"]).FuelEvent("refuel", T0, T0, 40.0, 60, 100)]
    s = summarize(pts, ev, 200.0)
    assert (s["start_l"], s["end_l"]) == (100, 80) and s["refueled_l"] == 40
    assert s["consumed_l"] == pytest.approx(60)                                        # 100 - 80 + 40
    assert s["l_per_100km"] == pytest.approx(30.0)
    drain = [__import__("services.fuel", fromlist=["FuelEvent"]).FuelEvent("drain", T0, T0, 15.0, 100, 85)]
    s2 = summarize(pts, drain, 200.0)
    assert s2["drained_l"] == 15 and s2["consumed_l"] == pytest.approx(5.0)            # 20 chiqdi, 15 tasi oqish => 5 dvigatel sarfi
    assert summarize(pts, [], 0.5)["l_per_100km"] is None                              # <1 km: ma'nosiz
    empty = summarize([FuelPoint(T0, None, 0)], [], 10)
    assert empty["consumed_l"] is None and empty["start_l"] is None


def test_decimate_keeps_order_and_limits_size():
    pts = series(list(range(1000)))
    d = decimate(pts, 100)
    assert len(d) <= 101 and d[0] is pts[0] and d[-1] is pts[-1] and [p.t for p in d] == sorted(p.t for p in d)
    assert decimate(pts[:5], 100) == pts[:5]


def test_statistical_robustness_over_many_noisy_series():
    """Turgan joyda ±5 l shovqin: 200 ta tasodifiy qatorda yolg'on hodisa yo'q; xuddi shu shovqinda +30 l quyish doim topiladi."""
    false_pos = missed = 0
    for seed in range(200):
        rnd = random.Random(seed)
        flat = [100 + rnd.uniform(-5, 5) for _ in range(60)]
        _, ev = run(flat, window=5)
        false_pos += len(ev)
        filling = [60 + rnd.uniform(-5, 5) for _ in range(30)] + [90 + rnd.uniform(-5, 5) for _ in range(30)]
        _, ev2 = run(filling, window=5)
        missed += 0 if any(e.kind == "refuel" and 22 <= e.liters <= 38 for e in ev2) else 1
    assert false_pos == 0 and missed == 0, (false_pos, missed)


def test_overuse_detects_only_real_excess_and_ignores_short_trips():
    from services.fuel import overuse
    s = {"l_per_100km": 100.0, "distance_km": 20.0, "consumed_l": 20.0}
    r = overuse(s, norm=25, pct=30, min_km=10)
    assert r and round(r["over_pct"]) == 300 and round(r["expected_l"]) == 5 and round(r["extra_l"]) == 15      # 20 km: 20 l ketdi, 5 l bo'lishi kerak edi
    assert overuse({**s, "l_per_100km": 30.0, "consumed_l": 6.0}, 25, 30, 10) is None                          # +20% < 30%: signal yo'q
    assert overuse({**s, "distance_km": 3.0}, 25, 30, 10) is None                                              # qisqa masofa: shovqin
    assert overuse(s, None, 30, 10) is None and overuse(None, 25, 30, 10) is None                              # me'yor yo'q yoki hisob yo'q
    assert overuse({**s, "l_per_100km": None}, 25, 30, 10) is None
