import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import models  # noqa: F401
from database import Base, get_session
from main import app
from models import Organization, Role, User
from security.passwords import hash_password

PASSWORD = "Strong-Pass-123"

from config import settings  # noqa: E402

settings.login_rate_limit_per_min = 0   # testlarda ko'p marta kiriladi; tezlik cheklovi alohida testda yoqiladi


@pytest_asyncio.fixture
async def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest_asyncio.fixture
async def session(session_factory):
    async with session_factory() as s:
        yield s


@pytest_asyncio.fixture
async def client(session_factory):
    async def override():
        async with session_factory() as s:
            yield s
    app.dependency_overrides[get_session] = override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def seed(session_factory):
    """Ikki tashkilot, har birida admin va viewer; bitta super admin."""
    async with session_factory() as s:
        for code in ("super_admin", "org_admin", "manager", "dispatcher", "viewer"):
            s.add(Role(code=code, name=code))
        a, b = Organization(name="A"), Organization(name="B")
        s.add_all([a, b])
        await s.flush()
        h = hash_password(PASSWORD)
        users = {
            "root": User(email="root@x.uz", password_hash=h, full_name="Root", role_code="super_admin"),
            "admin_a": User(email="admin_a@x.uz", password_hash=h, full_name="AA", role_code="org_admin", organization_id=a.id),
            "viewer_a": User(email="viewer_a@x.uz", password_hash=h, full_name="VA", role_code="viewer", organization_id=a.id),
            "disp_a": User(email="disp_a@x.uz", password_hash=h, full_name="DA", role_code="dispatcher", organization_id=a.id),
            "admin_b": User(email="admin_b@x.uz", password_hash=h, full_name="AB", role_code="org_admin", organization_id=b.id),
        }
        s.add_all(users.values())
        await s.commit()
        return {"org_a": a.id, "org_b": b.id, **{k: v.id for k, v in users.items()}}


async def login(client, email, password=PASSWORD, **extra):
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password, **extra})


async def auth_header(client, email):
    r = await login(client, email)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
