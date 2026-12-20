import pyotp
import pytest
from sqlalchemy import select

from config import settings
from models import AuditLog, Device, Organization, RawPacket, User, UserSession
from security import secrets
from security.ratelimit import SlidingWindow, login_limiter
from tests.conftest import PASSWORD, auth_header

A = "/api/v1/admin"


async def test_admin_endpoints_are_super_admin_only(client, seed):
    ha, hv = await auth_header(client, "admin_a@x.uz"), await auth_header(client, "viewer_a@x.uz")
    for h in (ha, hv):
        for m, url in (("get", f"{A}/organizations"), ("get", f"{A}/devices"), ("get", f"{A}/system")):
            assert (await client.request(m, url, headers=h)).status_code == 403
        assert (await client.post(f"{A}/organizations", headers=h, json={})).status_code in (403, 422)
    assert (await client.get(f"{A}/organizations")).status_code == 401


async def test_create_organization_with_admin_and_audit(client, seed, session):
    h = await auth_header(client, "root@x.uz")
    body = {"name": "Yangi MChJ", "admin_email": "Boss@NEW.uz", "admin_full_name": "Boss Bossov", "admin_password": "Very-Strong-Pass-1"}
    r = await client.post(f"{A}/organizations", headers=h, json=body)
    assert r.status_code == 201 and r.json()["users"] == 1 and r.json()["status"] == "active"
    assert (await client.post(f"{A}/organizations", headers=h, json=body)).status_code == 409                       # nom takrori
    assert (await client.post(f"{A}/organizations", headers=h, json={**body, "name": "Boshqa", "admin_password": "123"})).status_code == 422
    assert (await client.post(f"{A}/organizations", headers=h, json={**body, "name": "Boshqa2"})).status_code == 409   # email band
    # yangi admin kira oladi va faqat o'z tashkilotini ko'radi
    r = await client.post("/api/v1/auth/login", json={"email": "boss@new.uz", "password": "Very-Strong-Pass-1"})
    assert r.status_code == 200
    hn = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert (await client.get("/api/v1/vehicles", headers=hn)).json()["total"] == 0
    assert (await client.get(f"{A}/organizations", headers=hn)).status_code == 403
    assert (await session.execute(select(AuditLog).where(AuditLog.action == "organization.create"))).scalars().first().after["name"] == "Yangi MChJ"
    names = [o["name"] for o in (await client.get(f"{A}/organizations", headers=h)).json()["items"]]
    assert "Yangi MChJ" in names and len(names) >= 3


async def test_blocking_organization_stops_login_sessions_and_device_ingest(client, seed, session_factory):
    from gps_gateway.ingest import IngestService
    h_root, h_a = await auth_header(client, "root@x.uz"), await auth_header(client, "admin_a@x.uz")
    async with session_factory() as s:
        s.add(Device(organization_id=seed["org_a"], imei="356938035643809", protocol="teltonika"))
        await s.commit()
    assert (await IngestService(session_factory).authenticate("356938035643809", "teltonika"))[1] == "ok"
    r = await client.patch(f"{A}/organizations/{seed['org_a']}", headers=h_root, json={"status": "blocked"})
    assert r.status_code == 200 and r.json()["status"] == "blocked"
    assert (await client.get("/api/v1/vehicles", headers=h_a)).status_code in (401, 403)            # mavjud token darhol ishlamaydi
    assert (await client.post("/api/v1/auth/login", json={"email": "admin_a@x.uz", "password": PASSWORD})).status_code == 403
    assert (await IngestService(session_factory).authenticate("356938035643809", "teltonika"))[1] == "org_blocked"
    async with session_factory() as s:
        assert all(x.revoked for x in (await s.execute(select(UserSession).join(User, User.id == UserSession.user_id)
                                                       .where(User.organization_id == seed["org_a"]))).scalars())
    # B tashkiloti ta'sirlanmaydi
    assert (await client.get("/api/v1/vehicles", headers=await auth_header(client, "admin_b@x.uz"))).status_code == 200
    # qayta yoqish
    await client.patch(f"{A}/organizations/{seed['org_a']}", headers=h_root, json={"status": "active"})
    assert (await client.post("/api/v1/auth/login", json={"email": "admin_a@x.uz", "password": PASSWORD})).status_code == 200
    assert (await client.patch(f"{A}/organizations/{seed['org_a']}", headers=h_root, json={"status": "weird"})).status_code == 422
    assert (await client.patch(f"{A}/organizations/00000000-0000-0000-0000-000000000000", headers=h_root, json={"name": "X1"})).status_code == 404


async def test_admin_devices_and_system(client, seed, session_factory):
    async with session_factory() as s:
        s.add_all([Device(organization_id=seed["org_a"], imei="111111111111111"), Device(organization_id=seed["org_b"], imei="222222222222222")])
        s.add(RawPacket(imei="111111111111111", protocol="teltonika", payload_hex="00", result="ok"))
        await s.commit()
    h = await auth_header(client, "root@x.uz")
    d = (await client.get(f"{A}/devices", headers=h, params={"q": "2222"})).json()
    assert d["total"] == 1 and d["items"][0]["imei"] == "222222222222222" and d["items"][0]["organization"]
    s = (await client.get(f"{A}/system", headers=h)).json()
    assert s["devices"] == 2 and s["organizations"] >= 2 and s["packets_24h"].get("ok") == 1 and s["database"] == "sqlite"


def test_mfa_secret_encryption_roundtrip_and_legacy_plaintext():
    enc = secrets.encrypt("JBSWY3DPEHPK3PXP")
    assert enc.startswith("enc1:") and "JBSWY3DP" not in enc and secrets.decrypt(enc) == "JBSWY3DPEHPK3PXP"
    assert secrets.decrypt("JBSWY3DPEHPK3PXP") == "JBSWY3DPEHPK3PXP"          # eski shifrlanmagan qiymat ham ishlaydi
    with pytest.raises(ValueError):
        secrets.decrypt("enc1:garbage")


async def test_mfa_secret_stored_encrypted_and_login_still_works(client, seed, session):
    h = await auth_header(client, "admin_a@x.uz")
    secret = (await client.post("/api/v1/auth/mfa/setup", headers=h)).json()["secret"]
    stored = (await session.execute(select(User.mfa_secret).where(User.email == "admin_a@x.uz"))).scalar_one()
    assert stored.startswith("enc1:") and secret not in stored
    assert (await client.post("/api/v1/auth/mfa/verify", headers=h, json={"code": pyotp.TOTP(secret).now()})).status_code == 204
    r = await client.post("/api/v1/auth/login", json={"email": "admin_a@x.uz", "password": PASSWORD})
    assert r.status_code == 401 and r.json()["detail"] == "mfa_required"
    r = await client.post("/api/v1/auth/login", json={"email": "admin_a@x.uz", "password": PASSWORD, "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200


def test_sliding_window_limits_and_recovers():
    t = [0.0]
    w = SlidingWindow(3, 10, clock=lambda: t[0])
    assert [w.allow("ip") for _ in range(4)] == [True, True, True, False]
    assert w.allow("other")
    t[0] = 11
    assert w.allow("ip")


async def test_login_endpoint_rate_limited_per_ip(client, seed):
    settings.login_rate_limit_per_min = 3
    login_limiter.hits.clear()
    try:
        codes = [(await client.post("/api/v1/auth/login", json={"email": "nobody@x.uz", "password": "x"})).status_code for _ in range(5)]
        assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]
        r = await client.post("/api/v1/auth/login", json={"email": "nobody@x.uz", "password": "x"})
        assert r.headers["retry-after"] == "60"
    finally:
        settings.login_rate_limit_per_min = 0
        login_limiter.hits.clear()


async def test_security_headers_present(client, seed):
    r = await client.get("/api/v1/health")
    for k, v in {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "referrer-policy": "no-referrer", "cache-control": "no-store"}.items():
        assert r.headers.get(k) == v


# ================= PHASE 13 kod tuzatishlari =================
def test_client_ip_trusts_forwarded_for_only_from_trusted_proxy():
    from security.netutil import resolve_client_ip as ip
    assert ip("203.0.113.9", "1.2.3.4", "") == "203.0.113.9"                              # proksi sozlanmagan: sarlavha e'tiborsiz
    assert ip("203.0.113.9", "1.2.3.4", "10.0.0.0/8") == "203.0.113.9"                    # ishonchsiz manba soxtalashtira olmaydi
    assert ip("10.0.0.5", "1.2.3.4", "10.0.0.0/8") == "1.2.3.4"
    assert ip("10.0.0.5", "9.9.9.9, 1.2.3.4, 10.0.0.7", "10.0.0.0/8") == "1.2.3.4"        # o'ngdan: oxirgi ishonchsiz hop
    assert ip("10.0.0.5", "garbage", "10.0.0.0/8") == "10.0.0.5" and ip(None, "1.2.3.4", "10.0.0.0/8") is None


async def test_login_rate_limit_uses_forwarded_ip_only_behind_trusted_proxy(client, seed):
    settings.login_rate_limit_per_min = 2
    login_limiter.hits.clear()
    try:
        async def post(xff):
            return (await client.post("/api/v1/auth/login", headers={"x-forwarded-for": xff}, json={"email": "n@x.uz", "password": "x"})).status_code
        # ishonchli proksi YO'Q: sarlavha e'tiborsiz, hamma bitta IP ("testclient"): 3-chisi 429
        assert [await post("1.1.1.1"), await post("2.2.2.2"), await post("3.3.3.3")] == [401, 401, 429]
    finally:
        settings.login_rate_limit_per_min = 0
        settings.trusted_proxies = ""
        login_limiter.hits.clear()


def test_mfa_key_rotation_decrypts_old_and_rewraps_flag(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "old-key-old-key-old-key-old-key-1234")
    old = secrets.encrypt("JBSWY3DPEHPK3PXP")
    monkeypatch.setattr(settings, "secret_key", "new-key-new-key-new-key-new-key-1234")
    with pytest.raises(ValueError):
        secrets.decrypt(old)                                       # eski kalit ko'rsatilmaguncha ochilmaydi
    monkeypatch.setattr(settings, "secret_key_previous", "old-key-old-key-old-key-old-key-1234")
    assert secrets.decrypt(old) == "JBSWY3DPEHPK3PXP" and secrets.needs_rewrap(old)
    fresh = secrets.encrypt("JBSWY3DPEHPK3PXP")
    assert not secrets.needs_rewrap(fresh) and secrets.decrypt(fresh) == "JBSWY3DPEHPK3PXP"


async def test_unreadable_mfa_secret_gives_401_not_500(client, seed, session, monkeypatch):
    h = await auth_header(client, "admin_a@x.uz")
    secret = (await client.post("/api/v1/auth/mfa/setup", headers=h)).json()["secret"]
    await client.post("/api/v1/auth/mfa/verify", headers=h, json={"code": pyotp.TOTP(secret).now()})
    monkeypatch.setattr(settings, "secret_key", "rotated-key-rotated-key-rotated-key-12")        # kalit yo'qolgan/almashgan
    r = await client.post("/api/v1/auth/login", json={"email": "admin_a@x.uz", "password": PASSWORD, "code": "123456"})
    assert r.status_code == 401 and "Administratorga" in r.json()["detail"]


async def test_sensitive_endpoints_rate_limited(client, seed):
    from security.ratelimit import sensitive_limiter
    settings.sensitive_rate_limit_per_min = 2
    sensitive_limiter.hits.clear()
    try:
        codes = [(await client.post("/api/v1/auth/password/forgot", json={"email": "x@x.uz"})).status_code for _ in range(4)]
        assert codes == [202, 202, 429, 429]
        # boshqa endpoint alohida hisoblanadi
        assert (await client.post("/api/v1/auth/password/reset", json={"token": "x" * 20, "new_password": "Whatever-Pass-123"})).status_code != 429
    finally:
        settings.sensitive_rate_limit_per_min = 0
        sensitive_limiter.hits.clear()
