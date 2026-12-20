"""Migratsiya/sxema nazorati (PostgreSQL'siz): qotirilgan DDL modellar bilan mos va RLS hamma tenant jadvalini qamraydi.
PostgreSQL'da `alembic upgrade head` haqiqiy ishga tushirilishi ALOHIDA va hali NOT TESTED."""
import importlib.util
import pathlib
import re

from models.ddl import render_schema_sql, tenant_tables_in_models

ROOT = pathlib.Path(__file__).resolve().parent.parent
MIG = ROOT / "alembic" / "versions" / "0001_initial.py"
RLS_EXEMPT = {"users", "audit_log"}      # sabablari migratsiya sharhida yozilgan


def _migration():
    spec = importlib.util.spec_from_file_location("mig0001", MIG)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_frozen_schema_matches_models():
    """Model o'zgargan bo'lsa shu test yiqiladi: yangi migratsiya yozing (yoki hali ishga tushirilmagan bo'lsa scripts/freeze_schema.py)."""
    frozen = (ROOT / "alembic" / "versions" / "0001_schema.sql").read_text(encoding="utf-8")
    assert frozen == render_schema_sql(), "Modellar qotirilgan sxemadan farq qiladi: yangi Alembic migratsiyasi kerak"


def test_every_tenant_table_has_rls_policy_or_is_exempt():
    m = _migration()
    missing = tenant_tables_in_models() - set(m.TENANT_TABLES) - RLS_EXEMPT
    assert not missing, f"RLS siyosati yo'q jadvallar (organization_id bor): {sorted(missing)}"
    assert set(m.TENANT_TABLES) - tenant_tables_in_models() == set()


def test_policy_allows_service_bypass_and_tenant_match():
    m = _migration()
    assert "app.bypass_rls" in m.RLS_PREDICATE and "app.current_org" in m.RLS_PREDICATE
    src = MIG.read_text(encoding="utf-8")
    assert "WITH CHECK {RLS_PREDICATE}" in src and "FORCE ROW LEVEL SECURITY" in src


def test_migration_no_longer_uses_create_all():
    assert "create_all" not in MIG.read_text(encoding="utf-8").replace("`create_all`", "")


def test_schema_sql_is_valid_split_and_has_all_tables():
    stmts = [s for s in (ROOT / "alembic/versions/0001_schema.sql").read_text(encoding="utf-8").split(";\n\n") if s.strip()]
    tables = re.findall(r"CREATE TABLE (\w+)", "\n".join(stmts))
    assert "gps_points" not in tables and "fuel_sensors" in tables and "organizations" in tables
    assert tables.index("organizations") < tables.index("users")           # FK tartibi
