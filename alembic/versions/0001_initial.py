"""Boshlang'ich sxema (QOTIRILGAN): jadvallar 0001_schema.sql dan, PostGIS, GPS partitsiyalar, RLS, audit himoyasi, rollar.

MUHIM: bu migratsiya endi joriy modellarga bog'liq EMAS (avval `create_all` ishlatilardi). Model o'zgarsa, YANGI migratsiya (0002, ...) yozing;
tests/test_schema_migrations.py modellar bilan qotirilgan sxema farqini aniqlaydi. PostgreSQL'da hali hech qachon ishga tushirilmagan (NOT TESTED).
"""
import os
import pathlib
from datetime import date

from alembic import op

revision = "0001"
down_revision = None

SCHEMA_SQL = pathlib.Path(__file__).with_name("0001_schema.sql")

# RLS siyosati qo'llanadigan jadvallar (QOTIRILGAN). `users` va `audit_log` ataylab chiqarilgan: foydalanuvchi kirishda tenant hali noma'lum,
# audit jurnali esa Super Admin va xizmatlar tomonidan tashkilotlar bo'ylab o'qiladi (ilova darajasida filtrlanadi).
TENANT_TABLES = ["vehicles", "drivers", "devices", "device_assignments", "vehicle_documents",
                 "maintenance_records", "trips", "stops", "trip_builds", "geofences", "geofence_vehicles",
                 "geofence_states", "geofence_events", "events", "notification_rules", "notifications",
                 "notification_deliveries", "report_jobs", "fuel_sensors",
                 "driver_assignments", "gps_points"]
ROLES = [("super_admin", "Super Admin"), ("org_admin", "Tashkilot administratori"),
         ("manager", "Menejer"), ("dispatcher", "Dispetcher"), ("viewer", "Kuzatuvchi")]

# Tenant yoki xizmat/Super Admin "bypass" sozlamasi (database.apply_rls_context har tranzaksiyada o'rnatadi)
RLS_PREDICATE = ("(current_setting('app.bypass_rls', true) = 'on' "
                 "OR organization_id::text = current_setting('app.current_org', true))")


def _month_start(d: date, add: int = 0) -> date:
    m = d.year * 12 + d.month - 1 + add
    return date(m // 12, m % 12 + 1, 1)


def upgrade():
    conn = op.get_bind()
    # PostGIS: productionda MAJBURIY (REQUIRE_POSTGIS=1, standart). Ilova kodi hozircha `geom` ustunini ishlatmaydi (geozona hisobi Python'da),
    # shuning uchun PostGIS'siz oddiy PostgreSQL'da sinash uchun REQUIRE_POSTGIS=0 beriladi: geom ustuni va GiST indeks qo'shilmaydi.
    has_postgis = bool(conn.exec_driver_sql("SELECT 1 FROM pg_available_extensions WHERE name = 'postgis'").scalar())
    if not has_postgis and os.getenv("REQUIRE_POSTGIS", "1") == "1":
        raise RuntimeError("PostGIS kengaytmasi topilmadi. O'rnating yoki (faqat sinov uchun) REQUIRE_POSTGIS=0 bering.")
    if has_postgis:
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    for stmt in [s.strip() for s in SCHEMA_SQL.read_text(encoding="utf-8").split(";\n\n") if s.strip()]:
        conn.exec_driver_sql(stmt)

    op.execute("""
        CREATE TABLE gps_points (
            device_id uuid NOT NULL,
            gps_time timestamptz NOT NULL,
            organization_id uuid NOT NULL,
            vehicle_id uuid,
            received_at timestamptz NOT NULL DEFAULT now(),
            lat double precision NOT NULL CHECK (lat BETWEEN -90 AND 90),
            lon double precision NOT NULL CHECK (lon BETWEEN -180 AND 180),
            speed_kmh double precision, heading double precision, altitude double precision,
            satellites integer, ignition boolean, battery double precision,
            sensors jsonb, event_code varchar(30),
            """ + ("""geom geography(Point,4326) GENERATED ALWAYS AS
                (ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography) STORED,
            """ if has_postgis else "") + """PRIMARY KEY (device_id, gps_time)
        ) PARTITION BY RANGE (gps_time)""")
    op.execute("CREATE TABLE gps_points_default PARTITION OF gps_points DEFAULT")
    # Joriy va keyingi 3 oy partitsiyalari oldindan yaratiladi; keyingilarini workers/maintenance.py yaratib boradi.
    # (DEFAULT partitsiyada allaqachon qator bo'lsa, o'sha oraliqdagi partitsiya yaratib bo'lmaydi, shuning uchun partitsiyalar OLDINDAN yaratiladi.)
    today = date.today()
    for k in range(0, 4):
        a, b = _month_start(today, k), _month_start(today, k + 1)
        op.execute(f"CREATE TABLE gps_points_{a:%Y_%m} PARTITION OF gps_points FOR VALUES FROM ('{a}') TO ('{b}')")
    op.execute("CREATE INDEX ix_gps_points_vehicle_time ON gps_points (vehicle_id, gps_time)")
    op.execute("CREATE INDEX ix_gps_points_org ON gps_points (organization_id)")
    if has_postgis:
        op.execute("CREATE INDEX ix_gps_points_geom ON gps_points USING gist (geom)")   # TODO: yozuv yukini o'lchab qayta ko'rib chiqish (audit 2.3)
    op.execute("CREATE INDEX ix_gps_points_time_brin ON gps_points USING brin (gps_time)")

    # Tenant izolyatsiyasi (RLS). Ilova roli jadval egasi bo'lmasligi shart (FORCE bilan ham himoyalangan).
    for t in TENANT_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} USING {RLS_PREDICATE} WITH CHECK {RLS_PREDICATE}")

    # Audit log faqat qo'shiladi
    op.execute("""CREATE FUNCTION audit_log_immutable() RETURNS trigger AS $$
        BEGIN RAISE EXCEPTION 'audit_log o''zgartirilmaydi'; END $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log
        FOR EACH ROW EXECUTE FUNCTION audit_log_immutable()""")

    for code, name in ROLES:
        op.execute(f"INSERT INTO roles (code, name) VALUES ('{code}', '{name}')")


def downgrade():
    conn = op.get_bind()
    op.execute("DROP TABLE IF EXISTS gps_points CASCADE")
    names = [s.split("(")[0].split()[-1] for s in SCHEMA_SQL.read_text(encoding="utf-8").split(";\n\n") if s.strip().startswith("CREATE TABLE")]
    for n in reversed(names):
        conn.exec_driver_sql(f"DROP TABLE IF EXISTS {n} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS audit_log_immutable() CASCADE")
