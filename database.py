from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from config import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)

if engine.dialect.name == "sqlite":
    from sqlalchemy import event

    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # noqa: ANN001
        """Faqat dev/test (SQLite): WAL va NORMAL sinxronlash o'qish/yozishni parallel qiladi, 'database is locked' kamayadi."""
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=10000")
        cur.close()

SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def set_tenant(session: AsyncSession, org_id: UUID | None) -> None:
    """PostgreSQL RLS uchun tenant kontekstini o'rnatadi (tranzaksiya doirasida)."""
    if session.bind.dialect.name != "postgresql":
        return
    value = str(org_id) if org_id else ""
    await session.execute(text("SELECT set_config('app.current_org', :v, true)"), {"v": value})


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
