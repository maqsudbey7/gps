"""alembic/versions/0001_schema.sql ni modellardan qayta yozadi. FAQAT yangi bazaning baseline'ini yangilash kerak bo'lganda (bazaga
hali hech qachon qo'llanmagan bo'lsa) ishlating. Allaqachon ishlayotgan baza uchun o'zgarishlarni YANGI migratsiya sifatida yozing."""
import pathlib
import sys

sys.path.insert(0, ".")
from models.ddl import render_schema_sql  # noqa: E402

path = pathlib.Path("alembic/versions/0001_schema.sql")
path.write_text(render_schema_sql(), encoding="utf-8")
print(f"yozildi: {path} ({path.stat().st_size} bayt)")
