import uuid
from datetime import date, timedelta

import openpyxl
import pytest
from sqlalchemy import select

from models import AuditLog, Device, FuelSensor, GpsPoint, Vehicle
from services import trips as tsvc
from tests.conftest import auth_header
from tests.test_reports import R, get_file, make, run_all, sheets, table_rows
from tests.test_trips_api import DAY, START

F = "/api/v1/fuel"
TABLE = [[500, 0], [2500, 100], [4500, 200]]


def raw_for(l: float) -> float:
    return 500 + l / 200 * 4000


async def make_fuel_track(sf, org, plate="F1", imei="9", source="io_9"):
    """Turgan: 100 l (20 daq) -> quyish 100->160 (6 daq) -> turgan 160 (10 daq) -> 60 daq 60 km/soat, 160->140 l -> turgan (10 daq)."""
    plan = [(100.0, 0.0, 120)] + [(100 + 60 * i / 36, 0.0, 1) for i in range(1, 37)] + [(160.0, 0.0, 60)]
    plan += [(160 - 20 * i / 360, 60.0, 1) for i in range(1, 361)] + [(140.0, 0.0, 60)]
    rows, t, lat = [], START, 41.0
    for lvl, spd, reps in plan:
        for _ in range(reps):
            if spd:
                lat += spd / 3.6 * 10 / 111195.0
            rows.append((t, lat, spd, raw_for(lvl)))
            t += timedelta(seconds=10)
    async with sf() as s:
        v = Vehicle(organization_id=org, plate_number=plate)
        s.add(v)
        await s.flush()
        d = Device(organization_id=org, imei=imei, vehicle_id=v.id)
        s.add(d)
        await s.flush()
        for t, la, spd, raw in rows:
            s.add(GpsPoint(device_id=d.id, gps_time=t, organization_id=org, vehicle_id=v.id, lat=la, lon=69.0, speed_kmh=spd, ignition=bool(spd),
                           received_at=t + timedelta(seconds=1), sensors={source: round(raw), "io_239": int(bool(spd))}))
        await s.commit()
        return v.id


async def put(client, h, vid, **kw):
    body = {"source": "io_9", "tank_capacity_l": 200, "calibration": TABLE, **kw}
    return await client.put(f"{F}/vehicles/{vid}/sensor", headers=h, json=body)


async def test_sensor_config_validation_audit_and_delete(client, seed, session_factory, session):
    vid = await make_fuel_track(session_factory, seed["org_a"])
    h = await auth_header(client, "admin_a@x.uz")
    assert (await client.get(f"{F}/vehicles/{vid}/sensor", headers=h)).json()["configured"] is False
    bad = [dict(source="9"), dict(source="io_x"), dict(source="io_123456"), dict(calibration=[[1, 2]]), dict(calibration=[[1, 0], [1, 5]]),
           dict(calibration=[[1, 0], [2, 50], [3, 10]]), dict(calibration=[[1, -1], [2, 5]]), dict(calibration=[[1, 0], [2, 500]]),
           dict(tank_capacity_l=0), dict(smoothing=0), dict(smoothing=99), dict(refuel_min_l=0), dict(calibration=[["a", 1], [2, 3]])]
    for b in bad:
        assert (await put(client, h, vid, **b)).status_code == 422, b
    r = await put(client, h, vid, calibration=[[4500, 200], [500, 0], [2500, 100]])
    assert r.status_code == 200 and r.json()["calibration"] == TABLE and r.json()["calibrated"] is True               # tartiblanadi
    assert (await put(client, h, vid, calibration=[])).json()["calibrated"] is False                                    # xom rejim
    await put(client, h, vid, smoothing=7)
    a = (await session.execute(select(AuditLog).where(AuditLog.action == "fuel_sensor.update").order_by(AuditLog.at))).scalars().all()
    assert a[0].before is None and a[-1].before["smoothing"] == 5 and a[-1].after["smoothing"] == 7
    assert (await client.delete(f"{F}/vehicles/{vid}/sensor", headers=h)).status_code == 204
    assert (await client.get(f"{F}/vehicles/{vid}/sensor", headers=h)).json()["configured"] is False


async def test_detected_sources_lists_numeric_io_keys_only(client, seed, session_factory):
    vid = await make_fuel_track(session_factory, seed["org_a"])
    h = await auth_header(client, "admin_a@x.uz")
    # so'nggi 7 kunda emas (2026-03) — joriy sana bo'yicha qidirilgani uchun bo'sh; kalit qidiruvini to'g'ridan-to'g'ri tekshiramiz
    from services.fuel import detect_sources
    async with session_factory() as s:
        from datetime import datetime, timezone
        old = (await s.execute(select(GpsPoint).where(GpsPoint.vehicle_id == vid))).scalars().first()
        old.gps_time, old.sensors = datetime.now(timezone.utc), {"io_9": 2500, "io_239": 1, "priority": 1, "external_voltage_v": 12.5, "io_66": "dead"}
        await s.commit()
        src = await detect_sources(s, vid)
    assert [x["key"] for x in src] == ["io_239", "io_9"] and src[1] == {"key": "io_9", "last": 2500.0, "min": 2500.0, "max": 2500.0, "count": 1}
    d = (await client.get(f"{F}/vehicles/{vid}/sensor", headers=h)).json()
    assert {x["key"] for x in d["detected_sources"]} == {"io_239", "io_9"}


async def test_permissions_and_tenant_isolation(client, seed, session_factory):
    vid = await make_fuel_track(session_factory, seed["org_a"])
    ha, hb, hv, hd = [await auth_header(client, e) for e in ("admin_a@x.uz", "admin_b@x.uz", "viewer_a@x.uz", "disp_a@x.uz")]
    assert (await put(client, ha, vid)).status_code == 200
    assert (await client.get(f"{F}/vehicles/{vid}/sensor", headers=hv)).status_code == 200
    for h in (hv, hd):
        assert (await put(client, h, vid)).status_code == 403
        assert (await client.delete(f"{F}/vehicles/{vid}/sensor", headers=h)).status_code == 403
    for m, url in (("get", f"{F}/vehicles/{vid}/sensor"), ("put", f"{F}/vehicles/{vid}/sensor"), ("delete", f"{F}/vehicles/{vid}/sensor"),
                   ("get", f"{F}/vehicles/{vid}/levels")):
        r = await client.request(m, url, headers=hb, **({"json": {"source": "io_9"}} if m == "put" else {}))
        assert r.status_code == 404, (m, url)
    assert (await client.get(f"{F}/summary", headers=hb, params={"date_from": str(DAY)})).json()["vehicles"] == []
    assert (await client.get(f"{F}/summary")).status_code == 401


async def test_levels_raw_mode_never_shows_liters(client, seed, session_factory):
    vid = await make_fuel_track(session_factory, seed["org_a"])
    h = await auth_header(client, "admin_a@x.uz")
    assert (await client.get(f"{F}/vehicles/{vid}/levels", headers=h, params={"date_from": str(DAY)})).json()["configured"] is False
    await put(client, h, vid, calibration=[])
    r = (await client.get(f"{F}/vehicles/{vid}/levels", headers=h, params={"date_from": str(DAY)})).json()
    assert r["configured"] and r["calibrated"] is False and r["summary"] is None and r["events"] == []
    assert r["points"] and all(p["liters"] is None and p["raw"] is not None for p in r["points"]) and "litr hisoblanmaydi" in r["note"]


async def test_levels_calibrated_detects_refuel_and_computes_consumption(client, seed, session_factory):
    vid = await make_fuel_track(session_factory, seed["org_a"])
    h = await auth_header(client, "admin_a@x.uz")
    await put(client, h, vid)
    r = (await client.get(f"{F}/vehicles/{vid}/levels", headers=h, params={"date_from": str(DAY), "max_points": 200})).json()
    assert r["calibrated"] and len(r["points"]) <= 201 and r["total_points"] > 400
    assert [e["kind"] for e in r["events"]] == ["refuel"] and r["events"][0]["liters"] == pytest.approx(60, abs=6)
    s = r["summary"]
    assert s["start_l"] == pytest.approx(100, abs=1) and s["end_l"] == pytest.approx(140, abs=1.5) and s["refueled_l"] == pytest.approx(60, abs=6)
    assert s["distance_km"] == pytest.approx(60, rel=0.03) and s["consumed_l"] == pytest.approx(20, abs=7)
    assert s["l_per_100km"] == pytest.approx(s["consumed_l"] / s["distance_km"] * 100)
    first, last = r["points"][0], r["points"][-1]
    assert first["liters"] == pytest.approx(100, abs=1) and last["liters"] == pytest.approx(140, abs=1.5)


async def test_out_of_range_sensor_values_are_not_converted(client, seed, session_factory):
    vid = await make_fuel_track(session_factory, seed["org_a"])
    h = await auth_header(client, "admin_a@x.uz")
    await put(client, h, vid, calibration=[[500, 0], [1500, 50]])                  # jadval faqat 0–50 l ni qamraydi, datchik 100+ l beradi
    r = (await client.get(f"{F}/vehicles/{vid}/levels", headers=h, params={"date_from": str(DAY)})).json()
    assert all(p["liters"] is None for p in r["points"]) and r["events"] == [] and r["summary"]["consumed_l"] is None


async def test_summary_fleet_totals_and_uncalibrated_list(client, seed, session_factory):
    v1 = await make_fuel_track(session_factory, seed["org_a"], "F1", "9")
    v2 = await make_fuel_track(session_factory, seed["org_a"], "F2", "8")
    await make_fuel_track(session_factory, seed["org_a"], "F3", "7")                 # datchigi yo'q
    h = await auth_header(client, "admin_a@x.uz")
    await put(client, h, v1)
    await put(client, h, v2, calibration=[])                                            # sozlangan, lekin kalibrovkasiz
    s = (await client.get(f"{F}/summary", headers=h, params={"date_from": str(DAY)})).json()
    assert s["available"] and [r["plate_number"] for r in s["vehicles"]] == ["F1"] and s["uncalibrated"] == ["F2"]
    assert s["totals"]["consumed_l"] == pytest.approx(s["vehicles"][0]["consumed_l"]) and s["events"][0]["plate_number"] == "F1"
    assert (await client.get(f"{F}/summary", headers=h, params={"date_from": "2026-01-01", "date_to": "2026-03-01"})).status_code == 422
    assert (await client.get(f"{F}/vehicles/{v1}/levels", headers=h, params={"date_from": "2026-03-10", "date_to": "2026-03-01"})).status_code == 422


async def test_fuel_report_xlsx_and_uncalibrated_note(client, seed, session_factory):
    v1 = await make_fuel_track(session_factory, seed["org_a"], "F1", "9")
    v2 = await make_fuel_track(session_factory, seed["org_a"], "F2", "8")
    h = await auth_header(client, "admin_a@x.uz")
    await put(client, h, v1)
    await put(client, h, v2, calibration=[])
    job = (await make(client, h, "fuel", date_from=str(DAY), date_to=str(DAY))).json()
    await run_all(session_factory)
    s = sheets((await get_file(client, h, job["id"])).content)
    rows = [r for r in table_rows(s["Transportlar bo'yicha"]) if r[0] != "JAMI"]
    assert [r[0] for r in rows] == ["F1"] and rows[0][3] == pytest.approx(60, abs=6) and rows[0][7] == pytest.approx(20, abs=7)       # quyilgan, sarf
    notes = " ".join(str(r[0]) for r in s["Transportlar bo'yicha"] if r[0] and str(r[0]).startswith("Izoh"))
    assert "Kalibrovkasi yo'q" in notes and "F2" in notes
    ev = table_rows(next(v for k, v in s.items() if k.startswith("Quyish")))     # varaq nomi 28 belgigacha qisqartiriladi (Excel cheklovi)
    assert len(ev) == 1 and ev[0][1] == "quyildi"
    pdf = (await make(client, h, "fuel", "pdf", date_from=str(DAY), date_to=str(DAY))).json()
    await run_all(session_factory)
    assert (await get_file(client, h, pdf["id"])).content.startswith(b"%PDF-")


async def test_analytics_includes_fuel_section_and_honest_note_when_absent(client, seed, session_factory):
    vid = await make_fuel_track(session_factory, seed["org_a"])
    h = await auth_header(client, "admin_a@x.uz")
    p = {"date_from": str(DAY), "date_to": str(DAY)}
    o = (await client.get("/api/v1/analytics/overview", headers=h, params=p)).json()
    assert o["fuel"]["available"] is False and "sozlanmagan" in o["fuel"]["note"]
    await put(client, h, vid)
    o = (await client.get("/api/v1/analytics/overview", headers=h, params=p)).json()
    assert o["fuel"]["available"] is True and o["fuel"]["vehicles"][0]["plate_number"] == "F1" and o["fuel"]["totals"]["refueled_l"] > 40
