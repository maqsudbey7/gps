import smtplib
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select

from gps_gateway.ingest import IngestService
from gps_gateway.protocols.base import Position
from models import (Device, Event, Geofence, GeofenceEvent, GeofenceVehicle, Notification, NotificationDelivery, NotificationRule,
                    Organization, User, Vehicle)
from services import delivery
from services.delivery import SmtpTransport, TelegramTransport, deliver_pending
from services.events import EventEngine
from tests.conftest import auth_header

NOW = datetime(2026, 3, 5, 12, 0, 0, tzinfo=timezone.utc)
IMEI = "356938035643809"


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


class FakeTransport:
    def __init__(self, fail=0):
        self.sent, self.fail = [], fail

    async def send(self, user, subject, body):
        if self.fail:
            self.fail -= 1
            raise RuntimeError("HTTP 500")
        self.sent.append((user.email, subject, body))


def pos(sec, lat=41.0, lon=69.0, speed=30.0, ign=None, volt=None):
    return Position(gps_time=NOW - timedelta(minutes=30) + timedelta(seconds=sec), lat=lat, lon=lon, speed_kmh=speed, heading=0,
                    satellites=9, ignition=ign, sensors={"external_voltage_v": volt} if volt is not None else {})


@pytest.fixture
async def w(session_factory, seed):
    async with session_factory() as s:
        v = Vehicle(organization_id=seed["org_a"], plate_number="80A123BC")
        s.add(v)
        await s.flush()
        d = Device(organization_id=seed["org_a"], imei=IMEI, protocol="teltonika", vehicle_id=v.id)
        s.add(d)
        await s.commit()
        ids = {"vehicle": v.id, "device": d.id}
    clock = Clock()
    email, tg = FakeTransport(), FakeTransport()
    engine = EventEngine(session_factory, {"email": email, "telegram": tg}, clock)
    ingest = IngestService(session_factory, None, clock=clock, raw_log="errors", events=engine)
    info, _ = await ingest.authenticate(IMEI, "teltonika")

    async def rule(kind, params=None, channels=("web",), roles=None, vehicle_ids=(), cooldown=0, enabled=True):
        async with session_factory() as s:
            r = NotificationRule(organization_id=seed["org_a"], name=kind, kind=kind, enabled=enabled, params=params or {},
                                 channels=list(channels), roles=roles or ["org_admin", "manager", "dispatcher"],
                                 vehicle_ids=[str(x) for x in vehicle_ids], cooldown_s=cooldown)
            s.add(r)
            await s.commit()
            return r.id

    async def count(model, **kw):
        async with session_factory() as s:
            q = select(func.count()).select_from(model)
            for k, v in kw.items():
                q = q.where(getattr(model, k) == v)
            return (await s.execute(q)).scalar_one()

    async def feed(*positions):
        return await ingest.handle_positions(info, list(positions))

    return type("W", (), dict(ids=ids, seed=seed, sf=session_factory, clock=clock, email=email, tg=tg, engine=engine, ingest=ingest,
                              info=info, rule=rule, count=count, feed=feed))


async def notifs(w, **kw):
    async with w.sf() as s:
        q = select(Notification).order_by(Notification.created_at, Notification.title)
        for k, v in kw.items():
            q = q.where(getattr(Notification, k) == v)
        return (await s.execute(q)).scalars().all()


# ================= tezlik =================
async def test_speed_rule_fires_after_min_duration_once_and_rearms(w):
    await w.rule("speed_limit", {"speed_limit_kmh": 60, "min_duration_s": 10})
    await w.feed(pos(0, speed=50), pos(5, speed=70), pos(10, speed=72))
    assert await w.count(Notification) == 0                       # 5 s < 10 s
    await w.feed(pos(16, speed=75))
    n = await notifs(w)
    assert len(n) == 2 and {x.kind for x in n} == {"speed_limit"}  # org_admin + dispatcher (viewer olmaydi)
    assert "75 km/soat (chegara 60)" in n[0].body and "80A123BC" in n[0].title
    await w.feed(pos(20, speed=90), pos(30, speed=95))             # hali ham oshgan: takror yo'q
    assert await w.count(Notification) == 2
    await w.feed(pos(40, speed=50), pos(50, speed=80), pos(62, speed=80))   # tushdi (re-arm), yana oshdi
    assert await w.count(Notification) == 4 and await w.count(Event, kind="speed_limit") == 2


async def test_speed_hysteresis_prevents_flapping_near_limit(w):
    await w.rule("speed_limit", {"speed_limit_kmh": 60, "min_duration_s": 0})
    await w.feed(pos(0, speed=61), pos(10, speed=59), pos(20, speed=62), pos(30, speed=58.5), pos(40, speed=61))
    assert await w.count(Event, kind="speed_limit") == 1            # 57 dan past tushmaguncha qayta ishga tushmaydi


async def test_no_rule_means_no_event_or_notification(w):
    await w.feed(pos(0, speed=200), pos(20, speed=200))
    assert await w.count(Event) == 0 and await w.count(Notification) == 0


async def test_disabled_rule_and_vehicle_filter(w, session_factory, seed):
    await w.rule("speed_limit", {"speed_limit_kmh": 60, "min_duration_s": 0}, enabled=False)
    await w.rule("speed_limit", {"speed_limit_kmh": 60, "min_duration_s": 0}, vehicle_ids=[w.ids["vehicle"].__class__(int=1)])  # boshqa transport
    await w.feed(pos(0, speed=100), pos(10, speed=100))
    assert await w.count(Notification) == 0


async def test_cooldown_suppresses_repeat_notifications_but_not_events(w):
    await w.rule("speed_limit", {"speed_limit_kmh": 60, "min_duration_s": 0}, cooldown=600)
    await w.feed(pos(0, speed=80))
    await w.feed(pos(10, speed=40), pos(20, speed=80))             # 2-hodisa, cooldown ichida
    assert await w.count(Event, kind="speed_limit") == 2 and await w.count(Notification) == 2   # faqat birinchisi (2 qabul qiluvchi)
    w.clock.t += timedelta(seconds=601)
    await w.feed(pos(30, speed=40), pos(40, speed=80))
    assert await w.count(Notification) == 4


async def test_per_vehicle_limits_via_separate_rules(w, session_factory, seed):
    async with session_factory() as s:
        other = Vehicle(organization_id=seed["org_a"], plate_number="OTHER")
        s.add(other)
        await s.commit()
        oid = other.id
    await w.rule("speed_limit", {"speed_limit_kmh": 120, "min_duration_s": 0}, vehicle_ids=[oid])
    await w.rule("speed_limit", {"speed_limit_kmh": 40, "min_duration_s": 0}, vehicle_ids=[w.ids["vehicle"]])
    await w.feed(pos(0, speed=50))
    assert [("40" in x.body) for x in await notifs(w)] == [True, True]


# ================= kalit, quvvat, keskin harakat =================
async def test_ignition_events_only_on_change(w):
    await w.rule("ignition_on")
    await w.rule("ignition_off")
    await w.feed(pos(0, ign=False))                                # birinchi qiymat: hodisa yo'q
    assert await w.count(Event) == 0
    await w.feed(pos(10, ign=False), pos(20, ign=True), pos(30, ign=True), pos(40, ign=False), pos(50, ign=None))
    kinds = [e.kind for e in (await _events(w))]
    assert kinds == ["ignition_on", "ignition_off"]


async def _events(w):
    async with w.sf() as s:
        return (await s.execute(select(Event).order_by(Event.at))).scalars().all()


async def test_power_disconnected_once_per_drop(w):
    await w.rule("power_disconnected", {"min_voltage_v": 9})
    await w.feed(pos(0, volt=12.6), pos(10, volt=12.5), pos(20, volt=0.4), pos(30, volt=0.3))
    assert await w.count(Event, kind="power_disconnected") == 1
    await w.feed(pos(40, volt=12.6), pos(50, volt=0.2))
    assert await w.count(Event, kind="power_disconnected") == 2
    assert "0.2 V" in (await notifs(w))[-1].body


async def test_harsh_braking_and_acceleration_need_dense_reports(w):
    await w.rule("harsh_braking", {"threshold_kmh_per_s": 10})
    await w.rule("harsh_acceleration", {"threshold_kmh_per_s": 10})
    await w.feed(pos(0, speed=80), pos(2, speed=50), pos(4, speed=75))       # -15 km/s^2 (tormoz), +12.5 (tezlanish)
    assert [e.kind for e in await _events(w)] == ["harsh_braking", "harsh_acceleration"]
    await w.feed(pos(30, speed=0), pos(40, speed=100))                       # 10 s oraliq: ishonchsiz, hisoblanmaydi
    assert await w.count(Event) == 2
    await w.feed(pos(50, speed=100), pos(52, speed=95))                      # -2.5: chegaradan past
    assert await w.count(Event) == 2


async def test_late_packets_do_not_trigger_events(w):
    await w.rule("speed_limit", {"speed_limit_kmh": 60, "min_duration_s": 0})
    await w.feed(pos(100, speed=10))
    await w.feed(pos(10, speed=150))                                         # kech paket
    assert await w.count(Event) == 0


# ================= geozona =================
async def mkfence(w, **kw):
    base = dict(organization_id=w.seed["org_a"], name="Ombor", shape="circle", center_lat=41.0, center_lon=69.0, radius_m=500,
                all_vehicles=False, hysteresis_m=20, confirm_points=2, active=True)
    base.update(kw)
    async with w.sf() as s:
        g = Geofence(**base)
        s.add(g)
        await s.flush()
        if not base["all_vehicles"]:
            s.add(GeofenceVehicle(geofence_id=g.id, vehicle_id=w.ids["vehicle"], organization_id=w.seed["org_a"]))
        await s.commit()
        return g.id


M = 111_195.0
OUT, IN = 41.0 + 1000 / M, 41.0


async def test_geofence_enter_exit_with_duration_and_notifications(w):
    gid = await mkfence(w)
    await w.rule("geofence_enter")
    await w.rule("geofence_exit")
    await w.feed(pos(0, lat=OUT), pos(10, lat=OUT), pos(20, lat=IN), pos(30, lat=IN), pos(40, lat=IN), pos(50, lat=IN),
                 pos(60, lat=OUT), pos(70, lat=OUT))
    async with w.sf() as s:
        ev = (await s.execute(select(GeofenceEvent).order_by(GeofenceEvent.at))).scalars().all()
    assert [e.kind for e in ev] == ["enter", "exit"] and ev[0].duration_s is None and ev[1].duration_s == 40
    n = await notifs(w)
    assert sorted(x.kind for x in n) == ["geofence_enter"] * 2 + ["geofence_exit"] * 2
    assert any("«Ombor» zonasiga kirdi" in x.title for x in n) and any("Zonada 0 daq 40 s" in x.body for x in n)


async def test_geofence_events_recorded_even_without_rules(w):
    await mkfence(w)
    await w.feed(pos(0, lat=OUT), pos(10, lat=OUT), pos(20, lat=IN), pos(30, lat=IN))
    assert await w.count(GeofenceEvent) == 1 and await w.count(Notification) == 0


async def test_geofence_not_assigned_archived_inactive_do_nothing(w):
    async with w.sf() as s:
        s.add(Geofence(organization_id=w.seed["org_a"], name="Boshqa", shape="circle", center_lat=41.0, center_lon=69.0, radius_m=500,
                       all_vehicles=False, hysteresis_m=20, confirm_points=2, active=True))   # biriktirilmagan
        await s.commit()
    await mkfence(w, name="Arxiv", archived_at=NOW)
    await mkfence(w, name="Nofaol", active=False)
    await w.feed(pos(0, lat=OUT), pos(10, lat=OUT), pos(20, lat=IN), pos(30, lat=IN))
    assert await w.count(GeofenceEvent) == 0


async def test_geofence_all_vehicles_flag(w):
    await mkfence(w, all_vehicles=True)
    await w.feed(pos(0, lat=OUT), pos(10, lat=OUT), pos(20, lat=IN), pos(30, lat=IN))
    assert await w.count(GeofenceEvent) == 1


async def test_geofence_gps_noise_on_boundary_produces_no_events(w):
    import random
    await mkfence(w)
    rnd = random.Random(3)
    pts = [pos(0, lat=IN), pos(10, lat=IN)]
    pts += [pos(20 + i * 10, lat=41.0 + (500 + rnd.uniform(-12, 12)) / M) for i in range(100)]   # chegarada +-12 m (< gisterezis 20)
    await w.feed(*pts)
    assert await w.count(GeofenceEvent) == 0


async def test_geofence_schedule_records_but_does_not_notify_outside_window(w):
    # 12:00 UTC = 17:00 Toshkent; oyna 08:00-12:00 => tashqarida
    await mkfence(w, schedule={"days": None, "from": "08:00", "to": "12:00"})
    await w.rule("geofence_enter")
    await w.feed(pos(0, lat=OUT), pos(10, lat=OUT), pos(20, lat=IN), pos(30, lat=IN))
    async with w.sf() as s:
        ev = (await s.execute(select(GeofenceEvent))).scalar_one()
    assert ev.in_schedule is False and await w.count(Notification) == 0


async def test_rule_geofence_filter(w):
    g1 = await mkfence(w, name="A")
    await mkfence(w, name="B", center_lat=41.5)
    await w.rule("geofence_enter", {"geofence_ids": [str(g1)]})
    await w.feed(pos(0, lat=OUT), pos(10, lat=OUT), pos(20, lat=IN), pos(30, lat=IN))
    assert [("«A»" in n.title) for n in await notifs(w)] == [True, True]


# ================= monitor =================
async def set_dev(w, **kw):
    async with w.sf() as s:
        d = await s.get(Device, w.ids["device"])
        for k, v in kw.items():
            setattr(d, k, v)
        await s.commit()


async def test_offline_fires_once_resets_on_recovery_and_ignores_never_seen(w):
    await w.rule("offline", {"offline_minutes": 30})
    assert (await w.engine.run_monitor())["offline"] == 0                    # hech qachon ulanmagan
    await set_dev(w, last_seen_at=NOW - timedelta(minutes=40), last_lat=41.0, last_lon=69.0)
    assert (await w.engine.run_monitor())["offline"] == 1
    assert (await w.engine.run_monitor())["offline"] == 0                    # takror yo'q
    await set_dev(w, last_seen_at=NOW - timedelta(minutes=1))
    await w.engine.run_monitor()                                             # tiklandi
    await set_dev(w, last_seen_at=NOW - timedelta(minutes=45))
    assert (await w.engine.run_monitor())["offline"] == 1                    # yangi uzilish
    assert "40 daqiqa oldin" in (await notifs(w))[0].body


async def test_long_stop_once_per_stop_and_not_for_offline_devices(w):
    await w.rule("long_stop", {"long_stop_minutes": 30})
    await set_dev(w, last_seen_at=NOW - timedelta(minutes=1), stationary_since=NOW - timedelta(minutes=20))
    assert (await w.engine.run_monitor())["long_stop"] == 0                  # hali 30 daq emas
    await set_dev(w, stationary_since=NOW - timedelta(minutes=45))
    assert (await w.engine.run_monitor())["long_stop"] == 1
    assert (await w.engine.run_monitor())["long_stop"] == 0
    await set_dev(w, stationary_since=NOW - timedelta(minutes=50), last_seen_at=NOW - timedelta(hours=3))
    assert (await w.engine.run_monitor())["long_stop"] == 0                  # aloqa yo'q: "turibdi" deb bo'lmaydi
    await set_dev(w, stationary_since=NOW - timedelta(minutes=35), last_seen_at=NOW)   # yangi turish davri
    assert (await w.engine.run_monitor())["long_stop"] == 1


async def test_ingest_tracks_stationary_since(w):
    await w.feed(pos(0, speed=0), pos(10, speed=1), pos(20, speed=0))
    async with w.sf() as s:
        d = await s.get(Device, w.ids["device"])
    assert d.stationary_since is not None
    since = d.stationary_since
    await w.feed(pos(30, speed=0))
    async with w.sf() as s:
        assert (await s.get(Device, w.ids["device"])).stationary_since == since     # davom etmoqda: o'zgarmaydi
    await w.feed(pos(40, speed=40))
    async with w.sf() as s:
        assert (await s.get(Device, w.ids["device"])).stationary_since is None


# ================= yetkazish =================
async def test_channel_states_are_honest_when_not_configured(w, session_factory):
    engine = EventEngine(session_factory, {}, w.clock)       # hech qanday tashqi kanal sozlanmagan
    w.ingest.events = engine
    await w.rule("ignition_on", channels=("web", "email", "telegram", "sms"))
    await w.feed(pos(0, ign=False), pos(10, ign=True))
    async with session_factory() as s:
        rows = (await s.execute(select(NotificationDelivery))).scalars().all()
    by = {(r.channel): (r.status, r.detail) for r in rows}
    assert by["web"][0] == "sent" and by["email"] == ("skipped", "SMTP sozlanmagan")
    assert by["telegram"] == ("skipped", "Telegram bot tokeni sozlanmagan") and by["sms"] == ("skipped", "SMS provayder (Eskiz) sozlanmagan")


async def test_telegram_skipped_without_chat_id_then_delivered_with_it(w, session_factory):
    await w.rule("ignition_on", channels=("telegram",))
    async with session_factory() as s:
        u = (await s.execute(select(User).where(User.email == "admin_a@x.uz"))).scalar_one()
        u.telegram_chat_id = "123456789"
        await s.commit()
    await w.feed(pos(0, ign=False), pos(10, ign=True))
    async with session_factory() as s:
        rows = {(await s.get(Notification, r.notification_id)).user_id: r for r in (await s.execute(select(NotificationDelivery))).scalars()}
        admin = (await s.execute(select(User.id).where(User.email == "admin_a@x.uz"))).scalar_one()
    assert rows[admin].status == "pending"
    assert [r.status for k, r in rows.items() if k != admin] == ["skipped"]
    stats = await deliver_pending(session_factory, {"telegram": w.tg}, now=NOW)
    assert stats["sent"] == 1 and len(w.tg.sent) == 1 and "kalit yoqildi" in w.tg.sent[0][1]


async def test_delivery_retry_backoff_then_failed(w, session_factory):
    await w.rule("ignition_on", channels=("email",), roles=["org_admin"])
    await w.feed(pos(0, ign=False), pos(10, ign=True))
    flaky = FakeTransport(fail=99)
    s1 = await deliver_pending(session_factory, {"email": flaky}, now=NOW)
    assert s1 == {"sent": 0, "failed": 0, "retry": 1}
    assert (await deliver_pending(session_factory, {"email": flaky}, now=NOW + timedelta(seconds=30)))["retry"] == 0   # hali erta
    assert (await deliver_pending(session_factory, {"email": flaky}, now=NOW + timedelta(minutes=3)))["retry"] == 1
    assert (await deliver_pending(session_factory, {"email": flaky}, now=NOW + timedelta(minutes=30)))["failed"] == 1
    async with session_factory() as s:
        d = (await s.execute(select(NotificationDelivery))).scalar_one()
    assert d.status == "failed" and d.attempts == 3 and "HTTP 500" in d.detail
    assert (await deliver_pending(session_factory, {"email": FakeTransport()}, now=NOW + timedelta(hours=1)))["sent"] == 0   # failed qayta urilmaydi


async def test_delivery_recovers_after_transient_failure(w, session_factory):
    await w.rule("ignition_on", channels=("email",), roles=["org_admin"])
    await w.feed(pos(0, ign=False), pos(10, ign=True))
    t = FakeTransport(fail=1)
    await deliver_pending(session_factory, {"email": t}, now=NOW)
    s = await deliver_pending(session_factory, {"email": t}, now=NOW + timedelta(minutes=5))
    assert s["sent"] == 1 and t.sent[0][0] == "admin_a@x.uz"


async def test_telegram_transport_request_and_token_never_leaks_in_errors():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"], seen["json"] = str(req.url), req.content
        return httpx.Response(200, json={"ok": True})
    tr = TelegramTransport("SECRET:TOKEN", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    u = User(email="a@x.uz", telegram_chat_id="42")
    await tr.send(u, "Sarlavha", "Matn")
    assert seen["url"] == "https://api.telegram.org/botSECRET:TOKEN/sendMessage" and b'"chat_id":"42"' in seen["json"].replace(b" ", b"")
    bad = TelegramTransport("SECRET:TOKEN", httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401))))
    with pytest.raises(RuntimeError, match="HTTP 401"):
        await bad.send(u, "s", "b")

    def boom(req):
        raise httpx.ConnectError("failed for https://api.telegram.org/botSECRET:TOKEN/sendMessage")
    err = None
    try:
        await TelegramTransport("SECRET:TOKEN", httpx.AsyncClient(transport=httpx.MockTransport(boom))).send(u, "s", "b")
    except Exception as e:  # noqa: BLE001
        err = e
    assert err is not None and "SECRET" not in delivery._safe_detail(err) and delivery._safe_detail(err) == "ConnectError"
    with pytest.raises(ValueError):
        await tr.send(User(email="b@x.uz", telegram_chat_id=None), "s", "b")


async def test_smtp_transport_builds_safe_message(monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            sent["conn"] = (host, port)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context=None):
            sent["tls"] = True

        def login(self, u, p):
            sent["login"] = (u, p)

        def send_message(self, msg):
            sent["msg"] = msg
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    tr = SmtpTransport("smtp.example.com", 587, "user", "pw", "gps@example.com")
    await tr.send(User(email="a@x.uz"), "80A123BC: tezlik\r\nBcc: evil@x.uz", "Matn")
    m = sent["msg"]
    assert m["To"] == "a@x.uz" and "\n" not in m["Subject"] and m["Bcc"] is None
    assert sent["tls"] and sent["login"] == ("user", "pw") and sent["conn"] == ("smtp.example.com", 587)


async def test_event_engine_failure_never_breaks_ingestion(w, session_factory):
    class Broken:
        async def process_points(self, *a, **k):
            raise RuntimeError("boom")
    w.ingest.events = Broken()
    assert await w.feed(pos(0, speed=10)) == (1, "ok")
    async with session_factory() as s:
        assert (await s.execute(select(func.count()).select_from(Device).where(Device.last_lat.is_not(None)))).scalar_one() == 1


# ================= SOS, signal, holat, nosozlik (PHASE 12+) =================
def alarm_pos(code, sec=0, fix=True, **kw):
    p = pos(sec, **kw)
    p.event_code, p.has_fix = code, fix
    return p


async def test_sos_alarm_notifies_once_even_if_packet_is_resent(w):
    await w.rule("sos", cooldown=0)
    p = alarm_pos("sos", 10, lat=41.2, lon=69.1)
    assert await w.feed(p) == (1, "ok")
    n = await notifs(w)
    assert len(n) == 2 and all("SOS" in x.title and "41.20000, 69.10000" in x.body for x in n)           # org_admin + dispatcher
    assert await w.feed(alarm_pos("sos", 10, lat=41.2, lon=69.1)) == (1, "duplicate")                    # qurilma qayta yubordi
    assert await w.count(Notification) == 2 and await w.count(Event, kind="sos") == 1
    await w.feed(alarm_pos("sos", 60, lat=41.2, lon=69.1))                                                # yangi bosish: yangi signal
    assert await w.count(Event, kind="sos") == 2


async def test_sos_without_gps_fix_is_not_lost_and_uses_last_known_location(w):
    await w.rule("sos")
    await w.feed(pos(0, lat=41.5, lon=69.5))                          # oxirgi ma'lum joy
    ack = await w.feed(alarm_pos("sos", 30, fix=False, lat=0.0, lon=0.0))
    assert ack == (1, "invalid_data")                                  # nuqta saqlanmaydi (koordinata yo'q) ...
    n = await notifs(w)
    assert len(n) == 2 and "41.50000, 69.50000" in n[0].body            # ... lekin SOS yo'qolmadi, oxirgi joy bilan
    assert await w.count(Event, kind="sos") == 1


async def test_sos_without_any_known_location_says_so(w):
    await w.rule("sos")
    await w.feed(alarm_pos("sos", 5, fix=False, lat=0.0, lon=0.0))
    assert "Joylashuv noma'lum" in (await notifs(w))[0].body


async def test_power_cut_alarm_maps_to_power_disconnected(w):
    await w.rule("power_disconnected")
    await w.feed(alarm_pos("power_cut", 20))
    ev = await _events(w)
    assert [e.kind for e in ev] == ["power_disconnected"] and ev[0].data == {"source": "alarm"}


async def test_teltonika_sos_button_via_configured_io(w, session_factory):
    await w.rule("sos")
    await set_dev(w, config={"sos_io": 4})
    p = lambda sec, v: Position(gps_time=NOW - timedelta(minutes=30) + timedelta(seconds=sec), lat=41.0, lon=69.0, speed_kmh=0.0, satellites=9, sensors={"io_4": v})
    await w.feed(p(0, 0), p(10, 0))
    assert await w.count(Event, kind="sos") == 0
    await w.feed(p(20, 1), p(30, 1), p(40, 1))                         # bosilgan holatda turibdi: bitta signal
    assert await w.count(Event, kind="sos") == 1
    await w.feed(p(50, 0), p(60, 1))
    assert await w.count(Event, kind="sos") == 2


async def test_teltonika_without_sos_io_config_never_raises_sos(w):
    await w.rule("sos")
    p = Position(gps_time=NOW - timedelta(minutes=30), lat=41.0, lon=69.0, speed_kmh=0.0, satellites=9, sensors={"io_4": 1})
    await w.feed(p)
    assert await w.count(Event, kind="sos") == 0


async def test_status_packet_ignition_and_alarm_fire_on_change_only(w):
    await w.rule("ignition_on")
    await w.rule("sos")
    await w.ingest.touch(w.info, ignition=False)
    await w.ingest.touch(w.info, ignition=True)
    assert await w.count(Event, kind="ignition_on") == 1
    await w.ingest.touch(w.info, ignition=True, alarm="sos")
    await w.ingest.touch(w.info, ignition=True, alarm="sos")           # signal bayrog'i davom etmoqda: takror emas
    assert await w.count(Event, kind="sos") == 1
    await w.ingest.touch(w.info, ignition=True, alarm=None)            # keyingi holat paketida signal yo'q: bayroq tozalanadi
    await w.ingest.touch(w.info, ignition=True, alarm="sos")          # yana paydo bo'ldi
    assert await w.count(Event, kind="sos") == 2


async def test_device_malfunction_gps_missing_while_connected(w):
    await w.rule("device_malfunction", {"no_fix_minutes": 15})
    await set_dev(w, last_seen_at=NOW - timedelta(minutes=1), last_gps_time=NOW - timedelta(minutes=40), last_lat=41.0, last_lon=69.0)
    assert (await w.engine.run_monitor())["device_malfunction"] == 1
    assert (await w.engine.run_monitor())["device_malfunction"] == 0                      # takror yo'q
    assert "oxirgi koordinata 40 daqiqa oldin" in (await notifs(w))[0].body
    await set_dev(w, last_gps_time=NOW)                                                    # signal tiklandi
    await w.engine.run_monitor()
    await set_dev(w, last_gps_time=NOW - timedelta(minutes=30))
    assert (await w.engine.run_monitor())["device_malfunction"] == 1                      # yangi nosozlik


async def test_device_malfunction_not_for_offline_or_fresh_gps_and_never_fix(w):
    await w.rule("device_malfunction", {"no_fix_minutes": 15})
    await set_dev(w, last_seen_at=NOW - timedelta(hours=2), last_gps_time=NOW - timedelta(hours=3))
    assert (await w.engine.run_monitor())["device_malfunction"] == 0                      # aloqa yo'q: bu offline, nosozlik emas
    await set_dev(w, last_seen_at=NOW - timedelta(minutes=1), last_gps_time=NOW - timedelta(minutes=2))
    assert (await w.engine.run_monitor())["device_malfunction"] == 0                      # koordinata yangi
    await set_dev(w, last_gps_time=None)
    assert (await w.engine.run_monitor())["device_malfunction"] == 1
    assert "hech qachon koordinata kelmagan" in (await notifs(w))[0].body


async def test_no_fix_packets_keep_device_connected_so_malfunction_is_detectable(w):
    """Teltonika koordinatasiz (no fix) yozuv yuboradi: aloqa vaqti yangilanadi, lekin koordinata saqlanmaydi."""
    await w.rule("device_malfunction", {"no_fix_minutes": 5})
    await w.feed(pos(0, lat=41.0))                                                          # 30 daqiqa oldin yaxshi nuqta
    bad = Position(gps_time=NOW - timedelta(seconds=30), lat=0.0, lon=0.0, speed_kmh=0.0, satellites=0, has_fix=False)
    assert await w.feed(bad) == (1, "invalid_data")
    assert (await w.engine.run_monitor())["device_malfunction"] == 1


# ---- haqiqiy TCP orqali yangi adapterlar ----
async def _serve(w, adapter, protocol):
    from gps_gateway.server import GatewayServer
    async with w.sf() as s:
        (await s.get(Device, w.ids["device"])).protocol = protocol
        await s.commit()
    srv = GatewayServer(adapter, w.ingest)
    return srv, await srv.start("127.0.0.1", 0)


async def test_queclink_over_tcp_sos_flow(w):
    import asyncio
    from gps_gateway.protocols.queclink import QueclinkAdapter
    from tests.test_protocols_extra import gtmsg
    await w.rule("sos")
    srv, port = await _serve(w, QueclinkAdapter(), "queclink")
    try:
        r, wr = await asyncio.open_connection("127.0.0.1", port)
        wr.write(gtmsg("GTSOS", imei=IMEI, t="20260305114500", count="0A1B"))
        assert await asyncio.wait_for(r.readuntil(b"$"), 3) == b"+SACK:0A1B$"      # qurilma kutgan tasdiq
        await asyncio.sleep(0.2)
        n = await notifs(w)
        assert len(n) == 2 and "SOS" in n[0].title
        assert await w.count(Event, kind="sos") == 1
        wr.close()
    finally:
        await srv.stop()


async def test_sinotrack_over_tcp_position_flow(w):
    import asyncio
    from gps_gateway.protocols.sinotrack import SinotrackAdapter
    from models import GpsPoint
    srv, port = await _serve(w, SinotrackAdapter(), "sinotrack")
    try:
        r, wr = await asyncio.open_connection("127.0.0.1", port)
        wr.write(b"*HQ,356938035643809,V1,114500,A,4118.6660,N,06916.7820,E,10.00,90,050326,FFFFFBFF#")
        await asyncio.sleep(0.4)
        assert await w.count(GpsPoint) == 1
        async with w.sf() as s:
            d = await s.get(Device, w.ids["device"])
        assert d.last_lat == pytest.approx(41.311, abs=1e-3) and d.last_lon == pytest.approx(69.2797, abs=1e-3)
        wr.close()
    finally:
        await srv.stop()


async def test_concox_sos_over_tcp_without_gps_still_alerts(w):
    import asyncio
    from gps_gateway.protocols.concox import ConcoxAdapter, build_frame
    from tests.helpers.packets import c_login
    from tests.test_protocols_extra import alarm_content
    await w.rule("sos")
    srv, port = await _serve(w, ConcoxAdapter(), "concox")
    try:
        r, wr = await asyncio.open_connection("127.0.0.1", port)
        wr.write(c_login(IMEI))
        await asyncio.wait_for(r.readexactly(10), 3)
        wr.write(build_frame(0x16, alarm_content(0x01, fix=False), 5))
        assert await asyncio.wait_for(r.readexactly(10), 3) == build_frame(0x16, b"", 5)      # signal paketiga javob
        await asyncio.sleep(0.3)
        assert await w.count(Event, kind="sos") == 1
        wr.close()
    finally:
        await srv.stop()


# ================= SMS (Eskiz) =================
def eskiz_client(handler):
    import httpx
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_eskiz_login_then_send_with_bearer_and_normalised_phone():
    import httpx
    from services.delivery import EskizTransport
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.url.path, req.headers.get("authorization"), req.content.decode()))
        if req.url.path.endswith("/auth/login"):
            return httpx.Response(200, json={"data": {"token": "TKN"}})
        return httpx.Response(200, json={"status": "waiting"})
    tr = EskizTransport("a@x.uz", "PW", "4546", eskiz_client(handler))
    await tr.send(User(email="a@x.uz", phone="998901234567"), "Sarlavha", "Matn")
    await tr.send(User(email="a@x.uz", phone="+998 90 123-45-67"), "Yana", "Matn")
    paths = [p for p, _, _ in seen]
    assert paths == ["/api/auth/login", "/api/message/sms/send", "/api/message/sms/send"]           # token qayta ishlatildi
    assert seen[1][1] == "Bearer TKN" and "mobile_phone=998901234567" in seen[1][2] and "from=4546" in seen[1][2]


async def test_eskiz_relogins_once_on_401_and_never_leaks_credentials():
    import httpx
    from services.delivery import EskizTransport, _safe_detail
    state = {"logins": 0}

    def handler(req: httpx.Request):
        if req.url.path.endswith("/auth/login"):
            state["logins"] += 1
            return httpx.Response(200, json={"data": {"token": f"T{state['logins']}"}})
        return httpx.Response(401) if req.headers["authorization"] == "Bearer T1" else httpx.Response(200, json={})
    tr = EskizTransport("a@x.uz", "SECRETPW", client=eskiz_client(handler))
    await tr.send(User(email="a@x.uz", phone="998901234567"), "s", "b")
    assert state["logins"] == 2                                                                      # muddati tugagan token almashtirildi

    def broken(req: httpx.Request):
        raise httpx.ConnectError("failed https://notify.eskiz.uz/api/auth/login password=SECRETPW")
    err = None
    try:
        await EskizTransport("a@x.uz", "SECRETPW", client=eskiz_client(broken)).send(User(email="a", phone="998901234567"), "s", "b")
    except Exception as e:  # noqa: BLE001
        err = e
    assert err is not None and "SECRETPW" not in _safe_detail(err)
    bad_login = EskizTransport("a@x.uz", "SECRETPW", client=eskiz_client(lambda r: httpx.Response(401)))
    with pytest.raises(RuntimeError, match="HTTP 401"):
        await bad_login.send(User(email="a", phone="998901234567"), "s", "b")
    with pytest.raises(ValueError):
        await tr.send(User(email="a", phone="12345"), "s", "b")


async def test_sms_channel_states_by_phone_and_configuration(w, session_factory):
    await w.rule("ignition_on", channels=("sms",), roles=["org_admin", "dispatcher"])
    async with session_factory() as s:
        u = (await s.execute(select(User).where(User.email == "admin_a@x.uz"))).scalar_one()
        u.phone = "998901234567"
        await s.commit()
    engine = EventEngine(session_factory, {"sms": FakeTransport()}, w.clock)
    w.ingest.events = engine
    await w.feed(pos(0, ign=False), pos(10, ign=True))
    async with session_factory() as s:
        rows = {(await s.get(User, (await s.get(Notification, r.notification_id)).user_id)).email: (r.status, r.detail)
                for r in (await s.execute(select(NotificationDelivery))).scalars()}
    assert rows["admin_a@x.uz"] == ("pending", None) and rows["disp_a@x.uz"] == ("skipped", "Foydalanuvchida telefon raqami yo'q")
    stats = await deliver_pending(session_factory, {"sms": w.email}, now=NOW)
    assert stats["sent"] == 1 and w.email.sent[0][0] == "admin_a@x.uz"


# ================= haydovchi smenasi =================
async def assign_driver(w, shift):
    from models import Driver, DriverAssignment
    async with w.sf() as s:
        d = Driver(organization_id=w.seed["org_a"], first_name="Ali", last_name="Valiyev", shift=shift)
        s.add(d)
        await s.flush()
        s.add(DriverAssignment(organization_id=w.seed["org_a"], driver_id=d.id, vehicle_id=w.ids["vehicle"]))
        await s.commit()


async def test_outside_shift_fires_once_per_drive_and_again_after_a_real_stop(w):
    # pos() vaqtlari ~11:30 UTC = 16:30 Toshkent; smena 06:00–12:00 => smenadan tashqari
    await assign_driver(w, {"days": None, "from": "06:00", "to": "12:00"})
    await w.rule("outside_shift")
    await w.feed(pos(0, speed=0), pos(10, speed=0))
    assert await w.count(Event, kind="outside_shift") == 0                                  # turibdi: harakat emas
    await w.feed(pos(20, speed=40), pos(30, speed=45), pos(40, speed=50))
    assert await w.count(Event, kind="outside_shift") == 1
    n = (await notifs(w))[0]
    assert "smenadan tashqari" in n.title and "Valiyev Ali" in n.body and "06:00–12:00" in n.body
    await w.feed(pos(50, speed=0), pos(100, speed=0), pos(110, speed=30))                   # qisqa to'xtash (<5 daq): yangi hodisa yo'q
    assert await w.count(Event, kind="outside_shift") == 1
    await w.feed(pos(120, speed=0), pos(440, speed=0), pos(450, speed=40))                  # 5+ daqiqa turdi, qayta yurdi
    assert await w.count(Event, kind="outside_shift") == 2


async def test_inside_shift_or_no_shift_or_no_driver_never_fires(w):
    await w.rule("outside_shift")
    await w.feed(pos(0, speed=40), pos(10, speed=40))                                       # haydovchi biriktirilmagan
    assert await w.count(Event) == 0
    await assign_driver(w, None)                                                             # smena belgilanmagan
    await w.feed(pos(20, speed=40), pos(30, speed=40))
    assert await w.count(Event) == 0


async def test_inside_shift_does_not_fire(w):
    await assign_driver(w, {"days": None, "from": "08:00", "to": "20:00"})                  # 16:30 smena ichida
    await w.rule("outside_shift")
    await w.feed(pos(0, speed=40), pos(10, speed=40))
    assert await w.count(Event) == 0


# ================= yoqilg'i bildirishnomalari =================
async def test_fuel_drain_and_refuel_notifications_once_and_min_liters_filter(w):
    from models import FuelSensor
    async with w.sf() as s:
        s.add(FuelSensor(organization_id=w.seed["org_a"], vehicle_id=w.ids["vehicle"], source="io_9", tank_capacity_l=200,
                         calibration=[[500, 0], [4500, 200]], smoothing=3, refuel_min_l=8, drain_min_l=10))
        await s.commit()
    await w.rule("fuel_drain")
    await w.rule("fuel_refuel", {"min_liters": 40})
    raw = lambda l: round(500 + l / 200 * 4000)  # noqa: E731
    t = [NOW - timedelta(minutes=90)]

    def P(level, speed=0.0):
        t[0] += timedelta(seconds=30)
        return Position(gps_time=t[0], lat=41.0, lon=69.0, speed_kmh=speed, satellites=9, sensors={"io_9": raw(level)})

    await w.feed(*[P(120) for _ in range(12)], *[P(90) for _ in range(12)])            # turgan joyda 120 -> 90 (30 l kamaydi)
    await w.feed(P(90, 40))                                                             # harakat: segmentni ajratadi
    assert (await w.engine.run_monitor())["fuel"] == 1
    n = await notifs(w)
    assert len(n) == 2 and "yoqilg'i keskin kamaydi (−30 l)" in n[0].title and "oqish yoki o'g'irlik" in n[0].body
    assert (await w.engine.run_monitor())["fuel"] == 0                                  # takror yo'q
    await w.feed(*[P(90) for _ in range(12)], *[P(150) for _ in range(12)], P(150, 40))   # +60 l quyildi
    assert (await w.engine.run_monitor())["fuel"] == 1
    assert any("quyildi (+60 l)" in x.title for x in await notifs(w))
    await w.feed(*[P(150) for _ in range(12)], *[P(170) for _ in range(12)], P(170, 40))  # +20 l < min_liters 40: bildirishnoma yo'q
    assert (await w.engine.run_monitor())["fuel"] == 0
    assert await w.count(Event, kind="fuel_refuel") == 1


async def test_fuel_alerts_skip_uncalibrated_sensor(w):
    from models import FuelSensor
    async with w.sf() as s:
        s.add(FuelSensor(organization_id=w.seed["org_a"], vehicle_id=w.ids["vehicle"], source="io_9", calibration=[]))
        await s.commit()
    await w.rule("fuel_drain")
    p = lambda sec, v: Position(gps_time=NOW - timedelta(minutes=30) + timedelta(seconds=sec), lat=41, lon=69, speed_kmh=0.0, satellites=9, sensors={"io_9": v})  # noqa: E731
    await w.feed(*[p(i * 10, 4000) for i in range(10)], *[p(100 + i * 10, 1000) for i in range(10)])
    assert (await w.engine.run_monitor())["fuel"] == 0 and await w.count(Notification) == 0


async def test_fuel_overuse_alert_when_consumption_far_above_norm(w):
    from models import FuelSensor
    async with w.sf() as s:
        s.add(FuelSensor(organization_id=w.seed["org_a"], vehicle_id=w.ids["vehicle"], source="io_9", tank_capacity_l=200,
                         calibration=[[500, 0], [4500, 200]], smoothing=3, norm_l_per_100km=25.0, overuse_pct=30.0))
        await s.commit()
    await w.rule("fuel_overuse", {"min_km": 10})
    raw = lambda l: round(500 + l / 200 * 4000)  # noqa: E731
    t0, pts = NOW - timedelta(minutes=100), []
    for i in range(60):                                               # 30 daqiqa turib (bak 120 l), keyin 20 km harakat va 20 l yo'qotish
        pts.append(Position(gps_time=t0 + timedelta(seconds=30 * i), lat=41.0, lon=69.0, speed_kmh=0.0, satellites=9, sensors={"io_9": raw(120)}))
    n = 80
    for i in range(n):
        lat = 41.0 + (20 / 111.195) * (i + 1) / n
        pts.append(Position(gps_time=t0 + timedelta(minutes=30, seconds=30 * i), lat=lat, lon=69.0, speed_kmh=60.0, satellites=9,
                            sensors={"io_9": raw(120 - 20 * (i + 1) / n)}))
    for i in range(60):
        pts.append(Position(gps_time=t0 + timedelta(minutes=70, seconds=30 * i), lat=41.0 + 20 / 111.195, lon=69.0, speed_kmh=0.0, satellites=9, sensors={"io_9": raw(100)}))
    await w.feed(*pts)
    assert (await w.engine.run_monitor())["fuel"] == 1
    n_ = await notifs(w)
    assert any("me'yordan" in x.title and "ortiq sarflandi" in x.title for x in n_)
    assert (await w.engine.run_monitor())["fuel"] == 0                # takror yo'q


async def test_fuel_overuse_silent_without_norm(w):
    from models import FuelSensor
    async with w.sf() as s:
        s.add(FuelSensor(organization_id=w.seed["org_a"], vehicle_id=w.ids["vehicle"], source="io_9", calibration=[[500, 0], [4500, 200]]))
        await s.commit()
    await w.rule("fuel_overuse")
    await w.feed(Position(gps_time=NOW - timedelta(minutes=10), lat=41, lon=69, speed_kmh=50.0, satellites=9, sensors={"io_9": 2500}))
    assert (await w.engine.run_monitor())["fuel"] == 0 and await w.count(Notification) == 0
