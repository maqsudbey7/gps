"""Boshlang'ich sxema: jadvallar, PostGIS, GPS partitionlar, RLS, audit himoyasi, rollar."""
from alembic import op

import models  # noqa: F401
from database import Base

revision = "0001"
down_revision = None

TENANT_TABLES = ["vehicles", "drivers", "devices", "device_assignments", "vehicle_documents",
                 "maintenance_records", "trips", "stops", "trip_builds", "geofences", "geofence_vehicles",
                 "geofence_states", "geofence_events", "events", "notification_rules", "notifications",
                 "notification_deliveries", "report_jobs", "fuel_sensors",
                 "driver_assignments", "gps_points"]
ROLES = [("super_admin", "Super Admin"), ("org_admin", "Tashkilot administratori"),
         ("manager", "Menejer"), ("dispatcher", "Dispetcher"), ("viewer", "Kuzatuvchi")]


def upgrade():
    conn = op.get_bind()
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    # gps_points oylik partition bilan qo'lda yaratiladi
    tables = [t for n, t in Base.metadata.tables.items() if n != "gps_points"]
    Base.metadata.create_all(conn, tables=tables)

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
            geom geography(Point,4326) GENERATED ALWAYS AS
                (ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography) STORED,
            PRIMARY KEY (device_id, gps_time)
        ) PARTITION BY RANGE (gps_time)""")
    op.execute("CREATE TABLE gps_points_default PARTITION OF gps_points DEFAULT")
    op.execute("CREATE INDEX ix_gps_points_vehicle_time ON gps_points (vehicle_id, gps_time)")
    op.execute("CREATE INDEX ix_gps_points_org ON gps_points (organization_id)")
    op.execute("CREATE INDEX ix_gps_points_geom ON gps_points USING gist (geom)")
    op.execute("CREATE INDEX ix_gps_points_time_brin ON gps_points USING brin (gps_time)")

    # Tenant isolation (RLS). Ilova roli jadval egasi bo'lmasligi shart (FORCE bilan ham himoyalangan).
    for t in TENANT_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_isolation ON {t}
            USING (organization_id::text = current_setting('app.current_org', true))
            WITH CHECK (organization_id::text = current_setting('app.current_org', true))""")

    # Audit log faqat qo'shiladi
    op.execute("""CREATE FUNCTION audit_log_immutable() RETURNS trigger AS $$
        BEGIN RAISE EXCEPTION 'audit_log o''zgartirilmaydi'; END $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log
        FOR EACH ROW EXECUTE FUNCTION audit_log_immutable()""")

    for code, name in ROLES:
        op.execute(f"INSERT INTO roles (code, name) VALUES ('{code}', '{name}')")


def downgrade():
    op.execute("DROP TABLE IF EXISTS gps_points CASCADE")
    Base.metadata.drop_all(op.get_bind(), tables=[t for n, t in Base.metadata.tables.items() if n != "gps_points"])
