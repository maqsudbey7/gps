import pyotp
from sqlalchemy import select

from models import AuditLog, LoginHistory, User, UserSession
from tests.conftest import PASSWORD, auth_header, login


async def test_login_ok_and_me_protected(client, seed):
    r = await login(client, "admin_a@x.uz")
    assert r.status_code == 200 and r.json()["refresh_token"]
    assert (await client.get("/api/v1/users")).status_code == 401  # tokensiz


async def test_wrong_password_and_unknown_user_same_error(client, seed):
    r1 = await login(client, "admin_a@x.uz", "wrong")
    r2 = await login(client, "nobody@x.uz", "wrong")
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json()


async def test_lockout_after_5_failures(client, seed):
    for _ in range(5):
        await login(client, "admin_a@x.uz", "wrong")
    r = await login(client, "admin_a@x.uz")  # to'g'ri parol ham endi o'tmaydi
    assert r.status_code == 423


async def test_login_history_written(client, seed, session):
    await login(client, "admin_a@x.uz", "wrong")
    await login(client, "admin_a@x.uz")
    rows = (await session.execute(select(LoginHistory))).scalars().all()
    assert sorted(r.success for r in rows) == [False, True]
    assert (await session.execute(select(AuditLog).where(AuditLog.action == "auth.login"))).scalars().first()


async def test_refresh_rotation_and_reuse_detection(client, seed):
    t1 = (await login(client, "admin_a@x.uz")).json()
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": t1["refresh_token"]})
    assert r.status_code == 200
    t2 = r.json()
    assert t2["refresh_token"] != t1["refresh_token"]
    # eski token qayta ishlatildi -> rad etiladi va butun zanjir bekor qilinadi
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": t1["refresh_token"]})).status_code == 401
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": t2["refresh_token"]})).status_code == 401
    assert (await client.get("/api/v1/users", headers={"Authorization": f"Bearer {t2['access_token']}"})).status_code == 401


async def test_logout_revokes_access_token(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    assert (await client.get("/api/v1/users", headers=h)).status_code == 200
    assert (await client.post("/api/v1/auth/logout", headers=h)).status_code == 204
    assert (await client.get("/api/v1/users", headers=h)).status_code == 401


async def test_tampered_token_rejected(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    bad = {"Authorization": h["Authorization"][:-3] + "abc"}
    assert (await client.get("/api/v1/users", headers=bad)).status_code == 401


async def test_mfa_flow(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    secret = (await client.post("/api/v1/auth/mfa/setup", headers=h)).json()["secret"]
    assert (await client.post("/api/v1/auth/mfa/verify", headers=h, json={"code": "000000"})).status_code == 400
    code = pyotp.TOTP(secret).now()
    assert (await client.post("/api/v1/auth/mfa/verify", headers=h, json={"code": code})).status_code == 204
    r = await login(client, "admin_a@x.uz")
    assert r.status_code == 401 and r.json()["detail"] == "mfa_required"
    assert (await login(client, "admin_a@x.uz", code="123456")).status_code == 401
    assert (await login(client, "admin_a@x.uz", code=pyotp.TOTP(secret).now())).status_code == 200


async def test_password_reset_flow(client, seed, session, caplog):
    import logging
    caplog.set_level(logging.WARNING)
    r = await client.post("/api/v1/auth/password/forgot", json={"email": "admin_a@x.uz"})
    r2 = await client.post("/api/v1/auth/password/forgot", json={"email": "nobody@x.uz"})
    assert r.status_code == r2.status_code == 202 and r.json() == r2.json()  # email mavjudligi sezilmaydi
    token = next(rec.args[1] for rec in caplog.records if "tiklash tokeni" in rec.msg)
    old = await login(client, "admin_a@x.uz")
    assert (await client.post("/api/v1/auth/password/reset", json={"token": token, "new_password": "weak"})).status_code == 422
    new_pw = "Brand-New-Pass-9"
    assert (await client.post("/api/v1/auth/password/reset", json={"token": token, "new_password": new_pw})).status_code == 204
    assert (await client.post("/api/v1/auth/password/reset", json={"token": token, "new_password": new_pw})).status_code == 400  # bir martalik
    assert (await login(client, "admin_a@x.uz")).status_code == 401
    assert (await login(client, "admin_a@x.uz", new_pw)).status_code == 200
    # eski sessiyalar bekor qilingan
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": old.json()["refresh_token"]})).status_code == 401


async def test_me_returns_current_user_without_secrets(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    d = (await client.get("/api/v1/auth/me", headers=h)).json()
    assert d["email"] == "admin_a@x.uz" and d["role_code"] == "org_admin"
    assert "password_hash" not in d and "mfa_secret" not in d


async def test_me_lists_permissions_by_role(client, seed):
    v = (await client.get("/api/v1/auth/me", headers=await auth_header(client, "viewer_a@x.uz"))).json()
    d = (await client.get("/api/v1/auth/me", headers=await auth_header(client, "disp_a@x.uz"))).json()
    assert "vehicles.read" in v["permissions"] and "vehicles.write" not in v["permissions"]
    assert "vehicles.write" in d["permissions"]
