#!/bin/sh
# Postgres birinchi marta yaratilganda BIR MARTA ishlaydi. Ilova uchun superuser BO'LMAGAN rol yaratadi:
# superuser RLS (tashkilotlar orasidagi to'siq) ni aylanib o'tadi, shuning uchun ilova faqat shu rol bilan ulanadi.
set -e
psql -v ON_ERROR_STOP=1 -v pw="$APP_DB_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE ROLE navoi_app LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
GRANT CONNECT ON DATABASE $POSTGRES_DB TO navoi_app;
GRANT USAGE ON SCHEMA public TO navoi_app;
ALTER DEFAULT PRIVILEGES FOR ROLE $POSTGRES_USER IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO navoi_app;
ALTER DEFAULT PRIVILEGES FOR ROLE $POSTGRES_USER IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO navoi_app;
SQL
