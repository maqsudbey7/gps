"""RLS kontekstining KOD mantig'i (stub ulanish bilan). Haqiqiy PostgreSQL'da izolyatsiya NOT TESTED."""
import uuid
from types import SimpleNamespace

from sqlalchemy import select

from database import RLS_BYPASS, RLS_ORG, ServiceSessionLocal, apply_rls_context, set_tenant
from models import Vehicle


class Conn:
    def __init__(self, dialect="postgresql"):
        self.dialect = SimpleNamespace(name=dialect)
        self.calls = []

    def execute(self, stmt, params=None):
        self.calls.append((str(stmt), params))


def sess(**info):
    return SimpleNamespace(info=info)


def test_tenant_context_is_applied_per_transaction_with_org_value():
    org, c = uuid.uuid4(), Conn()
    apply_rls_context(sess(**{RLS_ORG: org}), c)
    sql, params = c.calls[0]
    assert "app.bypass_rls', 'off'" in sql and "app.current_org', :v, true" in sql and params == {"v": str(org)}


def test_no_org_means_empty_tenant_never_bypass():
    c = Conn()
    apply_rls_context(sess(), c)
    assert c.calls[0][1] == {"v": ""} and "'off'" in c.calls[0][0]


def test_bypass_sets_on_and_clears_org():
    c = Conn()
    apply_rls_context(sess(**{RLS_BYPASS: True, RLS_ORG: uuid.uuid4()}), c)
    sql, params = c.calls[0]
    assert "app.bypass_rls', 'on'" in sql and params is None


def test_sqlite_and_other_dialects_untouched():
    c = Conn("sqlite")
    apply_rls_context(sess(**{RLS_BYPASS: True}), c)
    assert c.calls == []


def test_service_sessions_bypass_but_api_sessions_do_not():
    assert ServiceSessionLocal().info.get(RLS_BYPASS) is True
    from database import SessionLocal
    assert not SessionLocal().info.get(RLS_BYPASS)


async def test_set_tenant_records_context_on_session_info_and_sqlite_still_works(session_factory):
    org = uuid.uuid4()
    async with session_factory() as s:
        await set_tenant(s, org)
        assert s.info[RLS_ORG] == org and s.info[RLS_BYPASS] is False
        await set_tenant(s, None, bypass=True)
        assert s.info[RLS_BYPASS] is True
        assert (await s.execute(select(Vehicle))).scalars().all() == []       # SQLite'da so'rovlar buzilmaydi


async def test_api_dependency_marks_super_admin_bypass_and_tenant_users_scoped(client, seed, monkeypatch):
    import dependencies
    seen = []
    real = dependencies.set_tenant

    async def spy(session, org_id, *, bypass=False):
        seen.append((org_id, bypass))
        await real(session, org_id, bypass=bypass)

    monkeypatch.setattr(dependencies, "set_tenant", spy)
    from tests.conftest import auth_header
    await client.get("/api/v1/admin/organizations", headers=await auth_header(client, "root@x.uz"))
    await client.get("/api/v1/vehicles", headers=await auth_header(client, "admin_a@x.uz"))
    assert (None, True) in seen and (seed["org_a"], False) in seen
