"""PostgreSQL integratsiya testlari. FAQAT `TEST_DATABASE_URL` berilganda ishlaydi (aks holda o'tkazib yuboriladi):

  TEST_DATABASE_URL=postgresql+asyncpg://postgres:PAROL@localhost:5432/postgres   (superuser: baza va rol yaratadi)
  TEST_REQUIRE_POSTGIS=1    (PostGIS o'rnatilgan bo'lsa; aks holda 0 — geom ustunsiz)

Har sessiyada alohida vaqtinchalik baza yaratiladi, `alembic upgrade head` (haqiqiy migratsiya) ishga tushadi va ilova roli
`NOSUPERUSER NOBYPASSRLS` bilan yaratiladi (superuser RLS ni aylanib o'tadi, shuning uchun testlar shu rol bilan ishlaydi).
DIQQAT: bu testlar HALI BIRON MARTA PostgreSQL'da ishga tushirilmagan (yozilgan muhitda PostgreSQL yo'q edi)."""
import asyncio
import os
import subprocess
import sys
import uuid

import pytest

PG_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_DATABASE_URL berilmagan (PostgreSQL kerak)")


def pytest_collection_modifyitems(config, items):
    if PG_URL:
        return
    skip = pytest.mark.skip(reason="TEST_DATABASE_URL berilmagan (PostgreSQL kerak)")
    for it in items:
        if "tests/pg" in str(it.fspath).replace("\\", "/"):
            it.add_marker(skip)


def _split(url: str):
    from sqlalchemy.engine import make_url
    u = make_url(url)
    return u


@pytest.fixture(scope="session")
def pg():
    from sqlalchemy.engine import make_url
    admin = make_url(PG_URL)
    suffix = uuid.uuid4().hex[:8]
    dbname, role, pw = f"navoi_pgtest_{suffix}", f"navoi_app_{suffix}", "app_test_pw_" + suffix
    import asyncpg

    async def admin_exec(sql_list, db="postgres"):
        c = await asyncpg.connect(user=admin.username, password=admin.password, host=admin.host, port=admin.port or 5432, database=db)
        try:
            for q in sql_list:
                await c.execute(q)
        finally:
            await c.close()

    asyncio.run(admin_exec([f'CREATE DATABASE "{dbname}"', f"CREATE ROLE {role} LOGIN PASSWORD '{pw}' NOSUPERUSER NOBYPASSRLS"]))
    owner_url = admin.set(database=dbname).render_as_string(hide_password=False)
    env = {**os.environ, "DATABASE_URL": owner_url, "REQUIRE_POSTGIS": os.getenv("TEST_REQUIRE_POSTGIS", "0")}
    r = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, capture_output=True, text=True, cwd=os.getcwd())
    assert r.returncode == 0, f"alembic upgrade xato berdi:\n{r.stdout}\n{r.stderr}"
    asyncio.run(admin_exec([f"GRANT USAGE ON SCHEMA public TO {role}", f"GRANT ALL ON ALL TABLES IN SCHEMA public TO {role}",
                            f"GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO {role}"], db=dbname))
    app_url = admin.set(database=dbname, username=role, password=pw).render_as_string(hide_password=False)
    yield {"owner_url": owner_url, "app_url": app_url, "dbname": dbname, "role": role}
    asyncio.run(admin_exec([f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)', f"DROP ROLE IF EXISTS {role}"]))


@pytest.fixture
async def engines(pg):
    from sqlalchemy.ext.asyncio import create_async_engine
    app = create_async_engine(pg["app_url"])
    owner = create_async_engine(pg["owner_url"])
    yield app, owner
    await app.dispose()
    await owner.dispose()


@pytest.fixture
def factories(engines):
    """(api_factory: tenant-sessiya, service_factory: bypass, owner_factory: jadval egasi + bypass)"""
    from sqlalchemy.ext.asyncio import async_sessionmaker
    app, owner = engines
    return (async_sessionmaker(app, expire_on_commit=False),
            async_sessionmaker(app, expire_on_commit=False, info={"rls_bypass": True}),
            async_sessionmaker(owner, expire_on_commit=False, info={"rls_bypass": True}))
