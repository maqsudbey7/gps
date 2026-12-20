"""PostgreSQL DDL'ni modellardan HOSIL QILADI (bazaga ulanmasdan). Migratsiya ichida emas, balki qotirilgan fayl (alembic/versions/0001_schema.sql)
ishlatiladi; bu modul faqat o'sha faylni yangilash (scripts/freeze_schema.py) va model o'zgarganda migratsiya unutilmaganini tekshirish uchun."""
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

import models  # noqa: F401  (barcha modellarni ro'yxatdan o'tkazadi)
from database import Base

PARTITIONED = {"gps_points"}   # migratsiyada qo'lda (PARTITION BY RANGE) yaratiladi


def render_schema_sql() -> str:
    dialect = postgresql.dialect()
    out: list[str] = []
    for t in Base.metadata.sorted_tables:
        if t.name in PARTITIONED:
            continue
        out.append(str(CreateTable(t).compile(dialect=dialect)).strip() + ";")
        for idx in sorted(t.indexes, key=lambda i: i.name or ""):
            out.append(str(CreateIndex(idx).compile(dialect=dialect)).strip() + ";")
    return "\n\n".join(out) + "\n"


def tenant_tables_in_models() -> set[str]:
    """`organization_id` ustuni bor jadvallar (RLS siyosati kerak bo'lishi mumkin bo'lganlar)."""
    return {t.name for t in Base.metadata.tables.values() if "organization_id" in t.c}
