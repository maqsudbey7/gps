from security.permissions import ROLE_PERMISSIONS, has_permission
from tests.conftest import PASSWORD, auth_header

NEW = {"password": PASSWORD, "full_name": "Yangi", "role_code": "viewer"}


async def test_viewer_cannot_create_or_list_users(client, seed):
    h = await auth_header(client, "viewer_a@x.uz")
    assert (await client.get("/api/v1/users", headers=h)).status_code == 403
    r = await client.post("/api/v1/users", headers=h, json={**NEW, "email": "n@x.uz"})
    assert r.status_code == 403


async def test_org_admin_lists_only_own_org(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    emails = {u["email"] for u in (await client.get("/api/v1/users", headers=h)).json()}
    assert emails == {"admin_a@x.uz", "viewer_a@x.uz", "disp_a@x.uz"}


async def test_org_admin_creates_user_in_own_org_ignoring_body_org(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    r = await client.post("/api/v1/users", headers=h,
                          json={**NEW, "email": "n@x.uz", "organization_id": str(seed["org_b"])})
    assert r.status_code == 201
    assert r.json()["organization_id"] == str(seed["org_a"])  # B tashkilotga yozib bo'lmaydi


async def test_cannot_touch_other_org_user(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    r = await client.patch(f"/api/v1/users/{seed['admin_b']}", headers=h, json={"is_active": False})
    assert r.status_code == 404


async def test_org_admin_cannot_grant_super_admin(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    r = await client.post("/api/v1/users", headers=h, json={**NEW, "email": "s@x.uz", "role_code": "super_admin"})
    assert r.status_code == 403
    r = await client.patch(f"/api/v1/users/{seed['viewer_a']}", headers=h, json={"role_code": "super_admin"})
    assert r.status_code == 403


async def test_super_admin_sees_all_and_creates_in_any_org(client, seed):
    h = await auth_header(client, "root@x.uz")
    assert len((await client.get("/api/v1/users", headers=h)).json()) == 5
    r = await client.post("/api/v1/users", headers=h,
                          json={**NEW, "email": "b2@x.uz", "organization_id": str(seed["org_b"])})
    assert r.status_code == 201 and r.json()["organization_id"] == str(seed["org_b"])


async def test_blocking_user_kills_their_session(client, seed):
    hv = await auth_header(client, "viewer_a@x.uz")
    ha = await auth_header(client, "admin_a@x.uz")
    assert (await client.patch(f"/api/v1/users/{seed['viewer_a']}", headers=ha, json={"is_active": False})).status_code == 200
    assert (await client.get("/api/v1/health/live", headers=hv)).status_code == 200  # ochiq endpoint
    from tests.conftest import login
    assert (await login(client, "viewer_a@x.uz")).status_code == 401
    assert (await client.patch(f"/api/v1/users/{seed['admin_a']}", headers=ha, json={"is_active": False})).status_code == 400


async def test_weak_password_and_duplicate_email_rejected(client, seed):
    h = await auth_header(client, "admin_a@x.uz")
    assert (await client.post("/api/v1/users", headers=h, json={**NEW, "email": "w@x.uz", "password": "short"})).status_code == 422
    assert (await client.post("/api/v1/users", headers=h, json={**NEW, "email": "VIEWER_A@x.uz"})).status_code == 409


def test_permission_matrix_sanity():
    assert not has_permission("viewer", "vehicles.write")
    assert has_permission("dispatcher", "vehicles.write")
    assert not has_permission("dispatcher", "users.write")
    assert has_permission("org_admin", "users.write")
    assert not has_permission("org_admin", "organizations.write")
    assert has_permission("super_admin", "organizations.write")
    assert not has_permission("nonexistent", "vehicles.read")
