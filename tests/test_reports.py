import io
import uuid
from datetime import date, datetime, timedelta, timezone

import openpyxl
import pytest
from sqlalchemy import select

from config import settings
from models import AuditLog, Device, Driver, DriverAssignment, Event, Geofence, GeofenceEvent, ReportJob, Vehicle
from services import report_data, report_jobs, report_render
from services import trips as tsvc
from tests.conftest import auth_header
from tests.test_trips_api import DAY, START, Track, put_track, two_trip_day

R = "/api/v1/reports"
A = "/api/v1/analytics"


@pytest.fixture(autouse=True)
def reports_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "reports_dir", str(tmp_path / "reports"))
    return tmp_path / "reports"


async def make(client, h, kind="daily", fmt="xlsx", **kw):
    r = await client.post(R, headers=h, json={"kind": kind, "format": fmt, **kw})
    return r


async def run_all(sf):
    return await report_jobs.process_queued(sf, limit=20)


def sheets(content: bytes):
    wb = openpyxl.load_workbook(io.BytesIO(content))
    return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}


def table_rows(sheet):
    """Sarlavha (4-qator) dan keyingi ma'lumot qatorlari."""
    return [r for r in sheet[4:] if any(c is not None for c in r) and not str(r[0]).startswith("Izoh:")]


async def get_file(client, h, job_id):
    r = await client.get(f"{R}/{job_id}/download", headers=h)
    assert r.status_code == 200, r.text
    return r


# ================= kindlar va validatsiya =================
async def test_kinds_catalog_marks_fuel_implemented(client, seed):
    h = await auth_header(client, "viewer_a@x.uz")
    ks = {k["kind"]: k for k in (await client.get(f"{R}/kinds", headers=h)).json()["kinds"]}
    assert ks["fuel"]["implemented"] is True and "kalibrovka" in ks["fuel"]["note"]
    assert all(ks[k]["implemented"] for k in ("daily", "weekly", "monthly", "vehicle", "driver", "route", "distance", "stops", "speed", "geofence", "devices"))


async def test_creation_validation_and_permissions(client, seed, session_factory):
    ha, hm, hv, hd, hb = [await auth_header(client, e) for e in ("admin_a@x.uz", "viewer_a@x.uz", "viewer_a@x.uz", "disp_a@x.uz", "admin_b@x.uz")]
    today = tsvc.today()
    vb = await put_track(session_factory, seed["org_b"], "B1", Track(), imei="b1")
    bad = [
        ({"kind": "bogus", "anchor_date": str(DAY)}, 422), ({"kind": "fuel", "anchor_date": str(DAY)}, 422),
        ({"kind": "daily", "format": "docx", "anchor_date": str(DAY)}, 422), ({"kind": "daily"}, 422),
        ({"kind": "daily", "anchor_date": str(today + timedelta(days=1))}, 422),
        ({"kind": "route"}, 422), ({"kind": "route", "date_from": "2026-03-10", "date_to": "2026-03-01"}, 422),
        ({"kind": "route", "date_from": "2025-01-01", "date_to": "2026-03-01"}, 422),
        ({"kind": "route", "date_from": "2026-03-01", "date_to": str(today + timedelta(days=3))}, 422),
        ({"kind": "vehicle", "date_from": "2026-03-01", "date_to": "2026-03-02"}, 422),
        ({"kind": "route", "date_from": "2026-03-01", "date_to": "2026-03-02", "vehicle_id": str(vb)}, 404),     # boshqa tashkilot
        ({"kind": "driver", "date_from": "2026-03-01", "date_to": "2026-03-02", "driver_id": str(uuid.uuid4())}, 404),
        ({"kind": "route", "date_from": "2026-03-01", "date_to": "2026-03-02", "vehicle_id": "not-a-uuid"}, 422),
    ]
    for body, code in bad:
        assert (await client.post(R, headers=ha, json=body)).status_code == code, body
    ok = await make(client, ha, "daily", anchor_date=str(DAY))
    assert ok.status_code == 202 and ok.json()["status"] == "queued" and ok.json()["params"] == {"anchor_date": str(DAY)}
    for h in (hv, hd):   # viewer/dispatcher: reports.write yo'q
        assert (await make(client, h, "daily", anchor_date=str(DAY))).status_code == 403
        assert (await client.get(R, headers=h)).status_code == 200
    assert (await client.post(R, json={"kind": "daily"})).status_code == 401


async def test_per_user_active_job_limit(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    for _ in range(report_jobs.MAX_ACTIVE_PER_USER):
        assert (await make(client, h, "daily", anchor_date=str(DAY))).status_code == 202
    assert (await make(client, h, "daily", anchor_date=str(DAY))).status_code == 429


# ================= davr hisoblash =================
def test_period_for_edges():
    assert report_data.period_for("daily", date(2026, 3, 5)) == (date(2026, 3, 5), date(2026, 3, 5))
    assert report_data.period_for("weekly", date(2026, 3, 5)) == (date(2026, 3, 2), date(2026, 3, 8))     # payshanba -> du..ya
    assert report_data.period_for("weekly", date(2026, 3, 8)) == (date(2026, 3, 2), date(2026, 3, 8))     # yakshanba o'sha hafta
    assert report_data.period_for("weekly", date(2026, 3, 2)) == (date(2026, 3, 2), date(2026, 3, 8))
    assert report_data.period_for("monthly", date(2026, 3, 5)) == (date(2026, 3, 1), date(2026, 3, 31))
    assert report_data.period_for("monthly", date(2024, 2, 10)) == (date(2024, 2, 1), date(2024, 2, 29))   # kabisa yili
    assert report_data.period_for("monthly", date(2026, 12, 31)) == (date(2026, 12, 1), date(2026, 12, 31))


# ================= mazmun (Excel) =================
async def test_daily_report_numbers_match_trips(client, seed, session_factory):
    await put_track(session_factory, seed["org_a"], "80A123BC", two_trip_day(), imei="1")
    await put_track(session_factory, seed["org_a"], "IDLE1", Track(), imei="2")      # faqat turgan transport
    h = await auth_header(client, "admin_a@x.uz")
    job = (await make(client, h, "daily", anchor_date=str(DAY))).json()
    assert await run_all(session_factory) == 1
    j = (await client.get(f"{R}/{job['id']}", headers=h)).json()
    assert j["status"] == "done" and j["size_bytes"] > 1000 and j["file_name"] == f"hisobot_daily_{DAY}.xlsx"
    s = sheets((await get_file(client, h, job["id"])).content)
    rows = table_rows(s["Transportlar bo'yicha"])
    by = {r[0]: r for r in rows}
    hdr = s["Transportlar bo'yicha"][3]
    assert hdr[:4] == ["Davlat raqami", "Nomi", "Masofa (km)", "Safarlar"]
    assert by["80A123BC"][2] == pytest.approx(15.0, rel=0.03) and by["80A123BC"][3] == 2
    assert by["80A123BC"][4] == pytest.approx(900 / 3600, abs=0.02) and by["80A123BC"][7] == 60       # harakat vaqti (soat), maks. tezlik
    assert by["80A123BC"][8] == pytest.approx(60, rel=0.04)
    assert by["IDLE1"][2] == 0 and by["IDLE1"][3] == 0 and by["IDLE1"][7] is None                   # harakatsiz transport ham ko'rinadi
    assert by["JAMI"][2] == pytest.approx(by["80A123BC"][2]) and by["JAMI"][3] == 2
    assert "Kunlar bo'yicha" not in s                                                                # bitta kun: kunlik jadval yo'q


async def test_weekly_and_monthly_have_day_table(client, seed, session_factory):
    await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    h = await auth_header(client, "admin_a@x.uz")
    jw = (await make(client, h, "weekly", anchor_date=str(DAY))).json()
    jm = (await make(client, h, "monthly", anchor_date=str(DAY))).json()
    await run_all(session_factory)
    sw = sheets((await get_file(client, h, jw["id"])).content)["Kunlar bo'yicha"]
    days = [r for r in table_rows(sw) if r[0] != "JAMI"]
    assert len(days) == 7 and days[0][0].date() == date(2026, 3, 2) and days[-1][0].date() == date(2026, 3, 8)
    assert [round(r[1], 1) for r in days].count(0.0) == 6 and days[3][1] == pytest.approx(15.0, rel=0.03)    # faqat payshanba
    sm = sheets((await get_file(client, h, jm["id"])).content)["Kunlar bo'yicha"]
    assert len([r for r in table_rows(sm) if r[0] != "JAMI"]) == 31


async def test_vehicle_report_has_days_trips_and_stops(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    h = await auth_header(client, "admin_a@x.uz")
    job = (await make(client, h, "vehicle", vehicle_id=str(vid), date_from=str(DAY), date_to=str(DAY))).json()
    await run_all(session_factory)
    s = sheets((await get_file(client, h, job["id"])).content)
    assert set(s) == {"Kunlar bo'yicha", "Safarlar", "To'xtashlar"}
    trips = [r for r in table_rows(s["Safarlar"]) if r[0] != "JAMI"]
    assert len(trips) == 2 and trips[0][5] == pytest.approx(10.0, rel=0.03)
    stops = [r for r in table_rows(s["To'xtashlar"]) if r[0] != "JAMI"]
    assert len(stops) == 3 and stops[-1][1] == "davom etmoqda" and stops[0][2] == pytest.approx(590 / 3600, abs=0.02)


async def test_distance_matrix(client, seed, session_factory):
    await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    h = await auth_header(client, "admin_a@x.uz")
    job = (await make(client, h, "distance", date_from=str(DAY - timedelta(days=1)), date_to=str(DAY + timedelta(days=1)))).json()
    await run_all(session_factory)
    s = sheets((await get_file(client, h, job["id"])).content)["Transport × kun (km)"]
    assert s[3][1:4] == ["04.03", "05.03", "06.03"] or len(s[3]) == 6
    row = next(r for r in table_rows(s) if r[0] == "A1")
    assert row[1] == 0 and row[2] == pytest.approx(15.0, rel=0.03) and row[3] == 0 and row[4] == pytest.approx(15.0, rel=0.03)
    assert next(r for r in table_rows(s) if r[0] == "JAMI")[4] == row[4]


async def test_driver_report_attributes_trips_by_assignment_history(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    async with session_factory() as s:
        d = Driver(organization_id=seed["org_a"], first_name="Ali", last_name="Valiyev")
        s.add(d)
        await s.flush()
        # birinchi safar boshlanishidan keyin biriktirilgan: faqat ikkinchi safar Aliga tegishli
        s.add(DriverAssignment(organization_id=seed["org_a"], driver_id=d.id, vehicle_id=vid, valid_from=START + timedelta(minutes=25)))
        await s.commit()
    h = await auth_header(client, "admin_a@x.uz")
    job = (await make(client, h, "driver", date_from=str(DAY), date_to=str(DAY))).json()
    await run_all(session_factory)
    rows = {r[0]: r for r in table_rows(next(iter(sheets((await get_file(client, h, job["id"])).content).values()))) if r[0] != "JAMI"}
    assert rows["Valiyev Ali"][2] == 1 and rows["Valiyev Ali"][1] == pytest.approx(5.0, rel=0.04)
    assert rows["Haydovchi biriktirilmagan"][2] == 1 and rows["Haydovchi biriktirilmagan"][1] == pytest.approx(10.0, rel=0.03)


async def test_route_stops_speed_geofence_and_devices_reports(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    t_evt = START + timedelta(minutes=15)
    async with session_factory() as s:
        s.add(Event(organization_id=seed["org_a"], vehicle_id=vid, kind="speed_limit", at=t_evt, lat=41.05, lon=69.0, data={"speed_kmh": 95, "limit_kmh": 60}))
        g = Geofence(organization_id=seed["org_a"], name="Ombor", shape="circle", center_lat=41, center_lon=69, radius_m=300)
        s.add(g)
        await s.flush()
        s.add_all([GeofenceEvent(organization_id=seed["org_a"], geofence_id=g.id, vehicle_id=vid, kind="enter", at=START, lat=41, lon=69),
                   GeofenceEvent(organization_id=seed["org_a"], geofence_id=g.id, vehicle_id=vid, kind="exit", at=START + timedelta(minutes=30),
                                 lat=41, lon=69, duration_s=1800)])
        await s.commit()
    h = await auth_header(client, "admin_a@x.uz")
    p = {"date_from": str(DAY), "date_to": str(DAY)}
    jobs = {k: (await make(client, h, k, **p)).json() for k in ("route", "stops", "speed", "geofence")}
    jobs["devices"] = (await make(client, h, "devices")).json()
    await run_all(session_factory)
    out = {k: sheets((await get_file(client, h, j["id"])).content) for k, j in jobs.items()}
    assert len([r for r in table_rows(out["route"]["Safarlar"]) if r[0] != "JAMI"]) == 2
    assert len([r for r in table_rows(out["stops"]["To'xtashlar"]) if r[0] != "JAMI"]) == 3
    ev = table_rows(out["speed"]["Hodisalar"])
    assert len(ev) == 1 and ev[0][0] == "A1" and ev[0][3] == 95 and ev[0][4] == 60 and ev[0][5] == "41.05000, 69.00000"
    assert next(r for r in table_rows(out["speed"]["Transportlar bo'yicha"]) if r[0] == "A1")[1] == 1
    g1 = table_rows(out["geofence"]["Geozona × transport"])[0]
    assert g1[:5] == ["Ombor", "A1", 1, 1, 0.5]                                                   # zonada 30 daqiqa = 0.5 soat
    dv = table_rows(out["devices"]["Qurilmalar"])
    assert dv[0][0] == "1" and dv[0][4] == "A1" and dv[0][5] == "offline"                         # last_seen yo'q: halol "offline"


async def test_speed_report_empty_without_rules_explains_why(client, seed, session_factory):
    await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    h = await auth_header(client, "admin_a@x.uz")
    job = (await make(client, h, "speed", date_from=str(DAY), date_to=str(DAY))).json()
    await run_all(session_factory)
    s = sheets((await get_file(client, h, job["id"])).content)
    assert table_rows(s["Hodisalar"]) == [] and any("qoidasi yoqilgan" in str(r[0]) for r in s["Hodisalar"] if r[0])


# ================= PDF =================
async def test_pdf_generated_including_cyrillic_names(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "01A001AA", two_trip_day(), imei="1")
    async with session_factory() as s:
        d = Driver(organization_id=seed["org_a"], first_name="Иван", last_name="Петров")
        s.add(d)
        await s.flush()
        s.add(DriverAssignment(organization_id=seed["org_a"], driver_id=d.id, vehicle_id=vid, valid_from=START - timedelta(days=1)))
        await s.commit()
    h = await auth_header(client, "admin_a@x.uz")
    j1 = (await make(client, h, "weekly", "pdf", anchor_date=str(DAY))).json()
    j2 = (await make(client, h, "driver", "pdf", date_from=str(DAY), date_to=str(DAY))).json()
    await run_all(session_factory)
    for j in (j1, j2):
        r = await get_file(client, h, j["id"])
        assert r.content.startswith(b"%PDF-") and r.headers["content-type"] == "application/pdf" and len(r.content) > 2000
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "private, no-store"


def test_pdf_too_many_rows_is_rejected_with_clear_message():
    big = report_data.ReportData("x", "y", [report_data.Table("t", [report_data.Col("a", "A")], [[i] for i in range(report_render.MAX_PDF_ROWS + 1)])])
    with pytest.raises(report_render.TooLarge, match="Excel"):
        report_render.render_pdf(big)


def test_excel_neutralises_formula_injection_and_converts_units():
    from services.report_data import Col, ReportData, Table
    d = ReportData("=EVIL()", "@x", [Table("T", [Col("a", "A"), Col("b", "B", "dur"), Col("c", "C", "dt"), Col("d", "D", "km")],
                                           [["=SUM(1)", 5400, datetime(2026, 3, 5, 1, 0, tzinfo=timezone.utc), 12.345], ["+cmd", None, None, None], ["-1+1", 0, None, 0]])])
    ws = next(iter(sheets(report_render.render_xlsx(d)).values()))
    assert ws[0][0] == "'=EVIL()" and ws[1][0] == "'@x"
    assert [r[0] for r in ws[4:7]] == ["'=SUM(1)", "'+cmd", "'-1+1"]
    assert ws[4][1] == 1.5 and ws[4][2] == datetime(2026, 3, 5, 6, 0) and ws[4][3] == 12.3          # 5400 s = 1.5 soat; 01:00 UTC = 06:00 Toshkent


async def test_user_text_with_formula_chars_is_escaped_in_real_report(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    async with session_factory() as s:
        (await s.get(Vehicle, vid)).name = '=HYPERLINK("http://evil")'
        await s.commit()
    h = await auth_header(client, "admin_a@x.uz")
    job = (await make(client, h, "daily", anchor_date=str(DAY))).json()
    await run_all(session_factory)
    rows = table_rows(sheets((await get_file(client, h, job["id"])).content)["Transportlar bo'yicha"])
    assert rows[0][1].startswith("'=HYPERLINK")


# ================= ish holatlari va xavfsizlik =================
async def test_download_states_traversal_and_expiry(client, seed, session_factory, reports_dir):
    await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    h = await auth_header(client, "admin_a@x.uz")
    job = (await make(client, h, "daily", anchor_date=str(DAY))).json()
    assert (await client.get(f"{R}/{job['id']}/download", headers=h)).status_code == 409           # hali tayyor emas
    await run_all(session_factory)
    assert (await client.get(f"{R}/{job['id']}/download", headers=h)).status_code == 200
    (outside := reports_dir.parent / "secret.txt").write_text("sir")
    async with session_factory() as s:
        j = await s.get(ReportJob, uuid.UUID(job["id"]))
        j.file_path = "../secret.txt"                                                              # bazadagi yo'l buzilgan bo'lsa ham
        await s.commit()
    r = await client.get(f"{R}/{job['id']}/download", headers=h)
    assert r.status_code == 410 and b"sir" not in r.content
    outside.unlink()


async def test_tenant_isolation_for_jobs_and_data(client, seed, session_factory):
    await put_track(session_factory, seed["org_a"], "A-ONLY", two_trip_day(), imei="1")
    await put_track(session_factory, seed["org_b"], "B-ONLY", two_trip_day(), imei="2")
    ha, hb = await auth_header(client, "admin_a@x.uz"), await auth_header(client, "admin_b@x.uz")
    ja = (await make(client, ha, "daily", anchor_date=str(DAY))).json()
    jb = (await make(client, hb, "daily", anchor_date=str(DAY))).json()
    await run_all(session_factory)
    assert (await client.get(R, headers=hb)).json()["total"] == 1
    for m, url in (("get", f"{R}/{ja['id']}"), ("get", f"{R}/{ja['id']}/download"), ("delete", f"{R}/{ja['id']}")):
        assert (await client.request(m, url, headers=hb)).status_code == 404, url
    plates_a = {r[0] for r in table_rows(sheets((await get_file(client, ha, ja["id"])).content)["Transportlar bo'yicha"])}
    plates_b = {r[0] for r in table_rows(sheets((await get_file(client, hb, jb["id"])).content)["Transportlar bo'yicha"])}
    assert "A-ONLY" in plates_a and "B-ONLY" not in plates_a and "B-ONLY" in plates_b and "A-ONLY" not in plates_b


async def test_failure_messages_are_safe(client, seed, session_factory, monkeypatch):
    h = await auth_header(client, "admin_a@x.uz")
    j1 = (await make(client, h, "daily", anchor_date=str(DAY))).json()
    j2 = (await make(client, h, "route", date_from=str(DAY), date_to=str(DAY))).json()

    async def boom(*a, **k):
        raise RuntimeError("DB parol=hunter2 /srv/secret/path")
    real = report_data.build

    async def build(session, org_id, org_name, kind, params):
        if kind == "daily":
            return await boom()
        raise ValueError("Maxsus tushunarli xato")
    monkeypatch.setattr(report_data, "build", build)
    await run_all(session_factory)
    a = (await client.get(f"{R}/{j1['id']}", headers=h)).json()
    b = (await client.get(f"{R}/{j2['id']}", headers=h)).json()
    assert a["status"] == "failed" and "hunter2" not in a["error"] and "secret" not in a["error"] and "ichki xatolik" in a["error"]
    assert b["status"] == "failed" and b["error"] == "Maxsus tushunarli xato"
    assert (await client.get(f"{R}/{a['id']}/download", headers=h)).status_code == 409


async def test_job_is_claimed_once(client, seed, session_factory):
    import asyncio
    await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    h = await auth_header(client, "admin_a@x.uz")
    job = (await make(client, h, "daily", anchor_date=str(DAY))).json()
    first = await report_jobs.process_job(session_factory, uuid.UUID(job["id"]))
    second = await report_jobs.process_job(session_factory, uuid.UUID(job["id"]))
    assert first == "done" and second is None                                                       # allaqachon olingan/bajarilgan


async def test_recover_stuck_and_cleanup_expired(client, seed, session_factory, reports_dir):
    await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    h = await auth_header(client, "admin_a@x.uz")
    done = (await make(client, h, "daily", anchor_date=str(DAY))).json()
    await run_all(session_factory)
    stuck = (await make(client, h, "daily", anchor_date=str(DAY))).json()
    old = datetime.now(timezone.utc) - timedelta(hours=1)
    async with session_factory() as s:
        j = await s.get(ReportJob, uuid.UUID(stuck["id"]))
        j.status, j.started_at = "running", old
        d = await s.get(ReportJob, uuid.UUID(done["id"]))
        d.finished_at = datetime.now(timezone.utc) - timedelta(days=40)
        await s.commit()
    assert await report_jobs.recover_stuck(session_factory) == 1
    assert (await client.get(f"{R}/{stuck['id']}", headers=h)).json()["status"] == "failed"
    assert len(list(reports_dir.rglob("*.xlsx"))) == 1
    assert await report_jobs.cleanup_expired(session_factory) == 1
    assert list(reports_dir.rglob("*.xlsx")) == []
    assert (await client.get(f"{R}/{done['id']}", headers=h)).json()["status"] == "expired"
    assert (await client.get(f"{R}/{done['id']}/download", headers=h)).status_code == 409


async def test_delete_report_removes_file_and_audits(client, seed, session_factory, reports_dir, session):
    await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    h = await auth_header(client, "admin_a@x.uz")
    job = (await make(client, h, "daily", anchor_date=str(DAY))).json()
    assert (await client.delete(f"{R}/{job['id']}", headers=h)).status_code == 409                 # bajarilmagan
    await run_all(session_factory)
    await get_file(client, h, job["id"])
    assert (await client.delete(f"{R}/{job['id']}", headers=await auth_header(client, "viewer_a@x.uz"))).status_code == 403
    assert (await client.delete(f"{R}/{job['id']}", headers=h)).status_code == 204
    assert list(reports_dir.rglob("*.xlsx")) == [] and (await client.get(f"{R}/{job['id']}", headers=h)).status_code == 404
    acts = [a.action for a in (await session.execute(select(AuditLog).where(AuditLog.entity == "report"))).scalars()]
    assert {"report.create", "report.download", "report.delete"} <= set(acts)


# ================= analitika =================
async def test_analytics_overview_formulas(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    await put_track(session_factory, seed["org_a"], "IDLE", Track(), imei="2")
    async with session_factory() as s:
        s.add(Event(organization_id=seed["org_a"], vehicle_id=vid, kind="speed_limit", at=START + timedelta(minutes=15), lat=41, lon=69, data={}))
        await s.commit()
    h = await auth_header(client, "viewer_a@x.uz")
    r = (await client.get(f"{A}/overview", headers=h, params={"date_from": str(DAY - timedelta(days=1)), "date_to": str(DAY + timedelta(days=1))})).json()
    t = r["totals"]
    assert t["distance_km"] == pytest.approx(15.0, rel=0.03) and t["trips"] == 2 and t["vehicles"] == 2 and t["active_vehicles"] == 1 and t["speeding"] == 1
    v = next(x for x in r["vehicles"] if x["plate_number"] == "A1")
    assert v["active_days"] == 1 and v["active_days_pct"] == pytest.approx(100 / 3)
    # ish vaqti = birinchi safar boshidan oxirgi safar oxirigacha; bo'sh turish = ish vaqti - harakat vaqti
    assert v["work_s"] == pytest.approx(10 * 60 + 10 * 60 + 5 * 60 + 10, abs=30) and v["idle_s"] == pytest.approx(v["work_s"] - v["moving_s"], abs=1)
    assert v["moving_pct"] == pytest.approx(v["moving_s"] / v["work_s"] * 100) and 55 < v["moving_pct"] < 65     # ~900 s / ~1510 s
    assert [d["distance_km"] > 0 for d in r["days"]] == [False, True, False] and r["days"][1]["date"] == str(DAY)
    assert next(x for x in r["vehicles"] if x["plate_number"] == "IDLE")["trips"] == 0
    assert r["fuel"]["available"] is False
    assert {x["imei"] for x in r["devices_attention"]} == {"1", "2"}                               # last_seen yo'q: offline ro'yxatida


async def test_analytics_limits_isolation_and_filters(client, seed, session_factory):
    va = await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    await put_track(session_factory, seed["org_b"], "B1", two_trip_day(), imei="2")
    ha, hb = await auth_header(client, "admin_a@x.uz"), await auth_header(client, "admin_b@x.uz")
    p = {"date_from": str(DAY), "date_to": str(DAY)}
    assert {x["plate_number"] for x in (await client.get(f"{A}/overview", headers=ha, params=p)).json()["vehicles"]} == {"A1"}
    assert (await client.get(f"{A}/overview", headers=hb, params={**p, "vehicle_id": str(va)})).status_code == 404
    assert (await client.get(f"{A}/overview", headers=ha, params={"date_from": "2026-01-01", "date_to": "2026-03-01"})).status_code == 422
    assert (await client.get(f"{A}/overview", headers=ha, params={"date_from": "2026-03-10", "date_to": "2026-03-01"})).status_code == 422
    assert len((await client.get(f"{A}/overview", headers=ha, params={**p, "vehicle_id": str(va)})).json()["vehicles"]) == 1
    assert (await client.get(f"{A}/overview")).status_code == 401
    assert (await client.get(f"{A}/overview", headers=await auth_header(client, "root@x.uz"))).status_code == 400


async def test_driver_report_splits_distance_by_shift(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    async with session_factory() as s:
        d = Driver(organization_id=seed["org_a"], first_name="Ali", last_name="Valiyev",
                   shift={"days": None, "from": "06:00", "to": "06:20"})                    # 1-safar (06:10) ichida, 2-safar (06:30+) tashqarida
        nod = Driver(organization_id=seed["org_a"], first_name="Vali", last_name="Karimov")
        s.add_all([d, nod])
        await s.flush()
        s.add(DriverAssignment(organization_id=seed["org_a"], driver_id=d.id, vehicle_id=vid, valid_from=START - timedelta(days=1)))
        await s.commit()
    h = await auth_header(client, "admin_a@x.uz")
    job = (await make(client, h, "driver", date_from=str(DAY), date_to=str(DAY))).json()
    await run_all(session_factory)
    sh = next(iter(sheets((await get_file(client, h, job["id"])).content).values()))
    rows = {r[0]: r for r in table_rows(sh) if r[0] != "JAMI"}
    ali = rows["Valiyev Ali"]
    assert ali[9] == pytest.approx(10.0, rel=0.03) and ali[10] == pytest.approx(5.0, rel=0.04)       # smena ichida / tashqari (km)
    ov = (await client.get(f"{A}/overview", headers=h, params={"date_from": str(DAY), "date_to": str(DAY)})).json()
    d0 = next(x for x in ov["drivers"] if x["name"] == "Valiyev Ali")
    assert d0["has_shift"] is True and d0["outside_shift_km"] == pytest.approx(5.0, rel=0.04)
