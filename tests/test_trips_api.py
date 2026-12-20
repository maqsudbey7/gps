import csv
import io
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from models import AuditLog, Device, Driver, DriverAssignment, GpsPoint, Trip, TripBuild, Vehicle
from services import trips as svc
from tests.conftest import auth_header

M = 111_195.0
DAY = date(2026, 3, 5)
START = svc.day_bounds(DAY)[0] + timedelta(hours=6)   # mahalliy 06:00


class Track:
    """DB'ga yoziladigan sintetik marshrut (10 s intervalda)."""

    def __init__(self, t=START, lat=41.0, lon=69.0):
        self.t, self.lat, self.lon, self.rows = t, lat, lon, []

    def park(self, minutes):
        for _ in range(int(minutes * 6)):
            self.rows.append((self.t, self.lat, self.lon, 0.0, False))
            self.t += timedelta(seconds=10)

    def drive(self, minutes, kmh=60.0):
        for _ in range(int(minutes * 6)):
            self.lat += kmh / 3.6 * 10 / M
            self.rows.append((self.t, self.lat, self.lon, kmh, True))
            self.t += timedelta(seconds=10)


async def put_track(sf, org, plate, track, imei="111", received=None, jump_idx=()):
    async with sf() as s:
        v = (await s.execute(select(Vehicle).where(Vehicle.organization_id == org, Vehicle.plate_number == plate))).scalar_one_or_none()
        if v is None:
            v = Vehicle(organization_id=org, plate_number=plate)
            s.add(v)
            await s.flush()
            s.add(Device(organization_id=org, imei=imei, vehicle_id=v.id))
            await s.flush()
        dev = (await s.execute(select(Device).where(Device.vehicle_id == v.id))).scalar_one()
        for i, (t, lat, lon, spd, ign) in enumerate(track.rows):
            s.add(GpsPoint(device_id=dev.id, gps_time=t, organization_id=org, vehicle_id=v.id, lat=lat, lon=lon, speed_kmh=spd,
                           ignition=ign, received_at=received or (t + timedelta(seconds=1)),
                           sensors={"suspect_jump": True} if i in jump_idx else None))
        await s.commit()
        return v.id


def two_trip_day() -> Track:
    t = Track()
    t.park(10)
    t.drive(10)
    t.park(10)
    t.drive(5)
    t.park(10)
    return t


async def test_trips_listed_with_metrics_driver_and_plate(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "80A123BC", two_trip_day())
    async with session_factory() as s:
        d = Driver(organization_id=seed["org_a"], first_name="Ali", last_name="Valiyev")
        s.add(d)
        await s.flush()
        s.add(DriverAssignment(organization_id=seed["org_a"], driver_id=d.id, vehicle_id=vid, valid_from=START - timedelta(days=1)))
        await s.commit()
    h = await auth_header(client, "viewer_a@x.uz")
    r = (await client.get("/api/v1/trips", headers=h, params={"vehicle_id": str(vid), "date_from": str(DAY)})).json()
    assert r["total"] == 2
    t1, t2 = sorted(r["items"], key=lambda x: x["started_at"])
    assert t1["distance_km"] == pytest.approx(10.0, rel=0.03) and t2["distance_km"] == pytest.approx(5.0, rel=0.04)
    assert t1["max_speed_kmh"] == 60 and t1["avg_speed_kmh"] == pytest.approx(60, rel=0.04)
    assert t1["vehicle_plate"] == "80A123BC" and t1["driver_name"] == "Valiyev Ali" and not t1["in_progress"]
    assert t1["day"] == str(DAY)


async def test_trips_are_persisted_and_not_rebuilt_without_new_data(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day())
    h = await auth_header(client, "viewer_a@x.uz")
    params = {"vehicle_id": str(vid), "date_from": str(DAY)}
    await client.get("/api/v1/trips", headers=h, params=params)
    async with session_factory() as s:
        ids1 = {t.id for t in (await s.execute(select(Trip))).scalars()}
        built1 = (await s.execute(select(TripBuild))).scalar_one().built_at
    await client.get("/api/v1/trips", headers=h, params=params)
    async with session_factory() as s:
        ids2 = {t.id for t in (await s.execute(select(Trip))).scalars()}
        built2 = (await s.execute(select(TripBuild))).scalar_one().built_at
    assert ids1 == ids2 and built1 == built2 and len(ids1) == 2   # qayta hisoblanmadi


async def test_late_arriving_points_trigger_rebuild(client, seed, session_factory):
    t = Track()
    t.park(10)
    t.drive(10)
    t.park(10)
    vid = await put_track(session_factory, seed["org_a"], "A1", t)
    h = await auth_header(client, "viewer_a@x.uz")
    params = {"vehicle_id": str(vid), "date_from": str(DAY)}
    assert (await client.get("/api/v1/trips", headers=h, params=params)).json()["total"] == 1
    t2 = Track(t=t.t, lat=t.lat)
    t2.drive(5)
    t2.park(10)
    await put_track(session_factory, seed["org_a"], "A1", t2, received=datetime.now(timezone.utc) + timedelta(minutes=1))
    assert (await client.get("/api/v1/trips", headers=h, params=params)).json()["total"] == 2


async def test_rules_change_rebuilds_and_is_validated_and_audited(client, seed, session_factory, session):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day())
    ha = await auth_header(client, "admin_a@x.uz")
    params = {"vehicle_id": str(vid), "date_from": str(DAY)}
    assert (await client.get("/api/v1/trips", headers=ha, params=params)).json()["total"] == 2
    r = await client.put("/api/v1/trips/rules", headers=ha, json={"min_stop_seconds": 1500})   # 25 daqiqa
    assert r.status_code == 200 and r.json()["rules"]["min_stop_seconds"] == 1500
    assert (await client.get("/api/v1/trips", headers=ha, params=params)).json()["total"] == 1   # 10 daq to'xtash endi safar ichida
    assert (await client.get("/api/v1/trips/rules", headers=ha)).json()["rules"]["min_stop_seconds"] == 1500
    for bad in ({"min_stop_seconds": 5}, {"moving_speed_kmh": 500}, {"bogus": 1}, {"min_stop_seconds": True}, {"min_stop_seconds": "300"}):
        assert (await client.put("/api/v1/trips/rules", headers=ha, json=bad)).status_code == 422, bad
    row = (await session.execute(select(AuditLog).where(AuditLog.action == "trip_rules.update"))).scalar_one()
    assert row.before["min_stop_seconds"] == 300 and row.after["min_stop_seconds"] == 1500


async def test_rules_permissions_and_org_scope(client, seed, session_factory):
    for who in ("viewer_a@x.uz", "disp_a@x.uz"):
        h = await auth_header(client, who)
        assert (await client.get("/api/v1/trips/rules", headers=h)).status_code == 200
        assert (await client.put("/api/v1/trips/rules", headers=h, json={"min_stop_seconds": 600})).status_code == 403
    ha, hb = await auth_header(client, "admin_a@x.uz"), await auth_header(client, "admin_b@x.uz")
    await client.put("/api/v1/trips/rules", headers=ha, json={"min_stop_seconds": 600})
    assert (await client.get("/api/v1/trips/rules", headers=hb)).json()["rules"]["min_stop_seconds"] == 300  # B ga ta'sir yo'q
    assert (await client.get("/api/v1/trips/rules")).status_code == 401


async def test_trip_crossing_local_midnight_is_split_by_day(client, seed, session_factory):
    midnight_utc = svc.day_bounds(DAY)[1]            # DAY tugashi = 19:00 UTC
    t = Track(t=midnight_utc - timedelta(minutes=5), lat=41.0)
    t.park(2)
    t.drive(10)
    t.park(10)
    vid = await put_track(session_factory, seed["org_a"], "A1", t)
    h = await auth_header(client, "viewer_a@x.uz")
    r = (await client.get("/api/v1/trips", headers=h, params={"vehicle_id": str(vid), "date_from": str(DAY), "date_to": str(DAY + timedelta(days=1))})).json()
    assert sorted(i["day"] for i in r["items"]) == [str(DAY), str(DAY + timedelta(days=1))]
    assert sum(i["distance_km"] for i in r["items"]) == pytest.approx(10.0, rel=0.08)


async def test_range_limits_and_validation(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day())
    h = await auth_header(client, "viewer_a@x.uz")
    g = lambda **p: client.get("/api/v1/trips", headers=h, params=p)  # noqa: E731
    assert (await g(vehicle_id=str(vid), date_from="2026-03-10", date_to="2026-03-01")).status_code == 422
    assert (await g(vehicle_id=str(vid), date_from="2026-01-01", date_to="2026-03-01")).status_code == 422  # > 31 kun
    assert (await g(date_from="2026-03-01", date_to="2026-03-10")).status_code == 422                       # flot bo'yicha > 3 kun
    assert (await g(vehicle_id=str(vid), date_from="not-a-date")).status_code == 422
    assert (await g(vehicle_id=str(vid), date_from=str(DAY), page_size=1000)).status_code == 422
    assert (await client.get(f"/api/v1/vehicles/{vid}/route", headers=h, params={"date_from": "2026-03-01", "date_to": "2026-03-20"})).status_code == 422


async def test_fleet_wide_listing_covers_only_own_org(client, seed, session_factory):
    await put_track(session_factory, seed["org_a"], "A1", two_trip_day(), imei="1")
    await put_track(session_factory, seed["org_b"], "B1", two_trip_day(), imei="2")
    ha, hb = await auth_header(client, "viewer_a@x.uz"), await auth_header(client, "admin_b@x.uz")
    ra = (await client.get("/api/v1/trips", headers=ha, params={"date_from": str(DAY)})).json()
    rb = (await client.get("/api/v1/trips", headers=hb, params={"date_from": str(DAY)})).json()
    assert ra["total"] == 2 and {i["vehicle_plate"] for i in ra["items"]} == {"A1"}
    assert rb["total"] == 2 and {i["vehicle_plate"] for i in rb["items"]} == {"B1"}


async def test_tenant_isolation_on_vehicle_scoped_endpoints(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day())
    hb = await auth_header(client, "admin_b@x.uz")
    ha = await auth_header(client, "viewer_a@x.uz")
    tid = (await client.get("/api/v1/trips", headers=ha, params={"vehicle_id": str(vid), "date_from": str(DAY)})).json()["items"][0]["id"]
    p = {"date_from": str(DAY)}
    for url in (f"/api/v1/vehicles/{vid}/route", f"/api/v1/vehicles/{vid}/points", f"/api/v1/vehicles/{vid}/route/export", f"/api/v1/trips/{tid}"):
        assert (await client.get(url, headers=hb, params=p)).status_code == 404, url
    assert (await client.get("/api/v1/trips", headers=hb, params={"vehicle_id": str(vid), "date_from": str(DAY)})).status_code == 404
    root = await auth_header(client, "root@x.uz")
    assert (await client.get("/api/v1/trips", headers=root)).status_code == 400  # tashkilot konteksti yo'q


async def test_route_summary_stops_and_simplification(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day())
    h = await auth_header(client, "viewer_a@x.uz")
    r = (await client.get(f"/api/v1/vehicles/{vid}/route", headers=h, params={"date_from": str(DAY)})).json()
    assert r["total_points"] == 10 * 6 + 10 * 6 + 10 * 6 + 5 * 6 + 10 * 6
    s = r["summary"]
    assert s["trips_count"] == 2 and s["distance_km"] == pytest.approx(15.0, rel=0.03) and s["max_speed_kmh"] == 60
    assert s["stops_count"] == 3 and s["stopped_s"] >= (10 + 10 + 10) * 60 - 180 and s["avg_speed_kmh"] == pytest.approx(60, rel=0.04)
    assert len(r["stops"]) == 3 and r["stops"][-1]["departed_at"] is None and r["stops"][0]["departed_at"] is not None
    # Soddalashtirish: to'g'ri chiziq 2 ta chekka nuqtaga yaqinlashadi, boshi/oxiri saqlanadi
    small = (await client.get(f"/api/v1/vehicles/{vid}/route", headers=h, params={"date_from": str(DAY), "max_points": 50})).json()
    assert small["simplified"] is True and len(small["points"]) <= 50
    assert small["points"][0][2] == r["points"][0][2] and small["points"][-1][2] == r["points"][-1][2]
    assert (await client.get(f"/api/v1/vehicles/{vid}/route", headers=h, params={"max_points": 10})).status_code == 422


async def test_suspect_jump_points_excluded_from_trips_but_visible_in_points(client, seed, session_factory):
    t = Track()
    t.park(6)
    t.drive(10)
    t.park(6)
    vid = await put_track(session_factory, seed["org_a"], "A1", t, jump_idx={50})
    h = await auth_header(client, "viewer_a@x.uz")
    trips = (await client.get("/api/v1/trips", headers=h, params={"vehicle_id": str(vid), "date_from": str(DAY)})).json()["items"]
    assert len(trips) == 1 and trips[0]["distance_km"] == pytest.approx(10.0, rel=0.03)
    pts = (await client.get(f"/api/v1/vehicles/{vid}/points", headers=h, params={"date_from": str(DAY), "limit": 5000})).json()["items"]
    assert len(pts) == len(t.rows) and sum(p["suspect_jump"] for p in pts) == 1


async def test_points_keyset_pagination_returns_every_point_exactly_once(client, seed, session_factory):
    t = Track()
    t.park(20)
    vid = await put_track(session_factory, seed["org_a"], "A1", t)
    h = await auth_header(client, "viewer_a@x.uz")
    seen, after = [], None
    for _ in range(20):
        params = {"date_from": str(DAY), "limit": 50}
        if after:
            params["after"] = after
        page = (await client.get(f"/api/v1/vehicles/{vid}/points", headers=h, params=params)).json()
        seen += [p["time"] for p in page["items"]]
        after = page["next_after"]
        if not after:
            break
    assert len(seen) == len(t.rows) == 120 and len(set(seen)) == 120 and seen == sorted(seen)
    assert (await client.get(f"/api/v1/vehicles/{vid}/points", headers=h, params={"limit": 6000})).status_code == 422


async def test_csv_export_streams_all_rows_with_local_time_and_audit(client, seed, session_factory, session):
    t = Track()
    t.park(60 * 14)            # 5040 nuqta
    t.park(5)                  # 5070: bo'lak (5000) chegarasidan o'tadi
    vid = await put_track(session_factory, seed["org_a"], "80 A/123;BC", t)
    h = await auth_header(client, "viewer_a@x.uz")
    r = await client.get(f"/api/v1/vehicles/{vid}/route/export", headers=h, params={"date_from": str(DAY), "format": "csv"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    cd = r.headers["content-disposition"]
    assert "80_A_123_BC" in cd and ";BC" not in cd and "/" not in cd.split("filename=")[1]
    text = r.content.decode("utf-8")
    assert text.startswith("\ufeff")
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    assert len(rows) - 1 == len(t.rows) == 5_070
    assert rows[1][0] == "05.03.2026 06:00:00" and rows[1][1].endswith("Z") and rows[1][2] == "41.000000"   # Toshkent vaqti
    a = (await session.execute(select(AuditLog).where(AuditLog.action == "route.export"))).scalar_one()
    assert a.after["format"] == "csv"


async def test_gpx_export_is_wellformed_and_escapes_plate(client, seed, session_factory):
    t = Track()
    t.drive(2)
    vid = await put_track(session_factory, seed["org_a"], "A<&>1", t)
    h = await auth_header(client, "viewer_a@x.uz")
    r = await client.get(f"/api/v1/vehicles/{vid}/route/export", headers=h, params={"date_from": str(DAY), "format": "gpx"})
    root = ET.fromstring(r.content)   # yaroqli XML (plate escape qilingan)
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    assert root.find("g:trk/g:name", ns).text == "A<&>1"
    assert len(root.findall(".//g:trkpt", ns)) == len(t.rows)
    assert (await client.get(f"/api/v1/vehicles/{vid}/route/export", headers=h, params={"format": "xlsx"})).status_code == 422


async def test_in_progress_trip_for_live_vehicle(client, seed, session_factory):
    now = datetime.now(timezone.utc)
    local = now.astimezone(svc.TASHKENT)
    if local.hour == 0 and local.minute < 15:
        pytest.skip("yarim tun chegarasi")
    t = Track(t=now - timedelta(minutes=8), lat=41.0)
    t.drive(7.5)
    vid = await put_track(session_factory, seed["org_a"], "LIVE1", t)
    h = await auth_header(client, "viewer_a@x.uz")
    r = (await client.get("/api/v1/trips", headers=h, params={"vehicle_id": str(vid), "date_from": str(local.date())})).json()
    assert r["total"] == 1 and r["items"][0]["in_progress"] is True


async def test_viewer_can_read_but_unauthenticated_cannot(client, seed, session_factory):
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day())
    assert (await client.get("/api/v1/trips", params={"vehicle_id": str(vid)})).status_code == 401
    assert (await client.get(f"/api/v1/vehicles/{vid}/route/export")).status_code == 401
    hv = await auth_header(client, "viewer_a@x.uz")
    assert (await client.get(f"/api/v1/vehicles/{vid}/route", headers=hv, params={"date_from": str(DAY)})).status_code == 200


async def test_api_timestamps_always_carry_utc_offset(client, seed, session_factory):
    """Zonasiz vaqt brauzerda mahalliy vaqt deb o'qilib, soatlar siljib ketardi."""
    vid = await put_track(session_factory, seed["org_a"], "A1", two_trip_day())
    h = await auth_header(client, "admin_a@x.uz")
    trip = (await client.get("/api/v1/trips", headers=h, params={"vehicle_id": str(vid), "date_from": str(DAY)})).json()["items"][0]
    assert trip["started_at"].endswith(("Z", "+00:00")) and trip["ended_at"].endswith(("Z", "+00:00"))
    stop = (await client.get(f"/api/v1/vehicles/{vid}/route", headers=h, params={"date_from": str(DAY)})).json()["stops"][0]
    assert stop["arrived_at"].endswith(("Z", "+00:00"))
    async with session_factory() as s:
        did = (await s.execute(select(Device.id).where(Device.vehicle_id == vid))).scalar_one()
        d = await s.get(Device, did)
        d.last_seen_at = datetime(2026, 3, 5, 10, 0)   # zonasiz, SQLite'dagidek
        await s.commit()
    dev = (await client.get(f"/api/v1/devices/{did}", headers=h)).json()
    assert dev["last_seen_at"].endswith(("Z", "+00:00"))
    diag = (await client.get(f"/api/v1/devices/{did}/diagnostics", headers=h)).json()
    assert diag["last_seen_at"].endswith(("Z", "+00:00"))
