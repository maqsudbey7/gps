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
# GPS gateway, ishchilar va boshqa xizmat jarayonlari uchun: RLS filtrisiz (ular tashkilotlar bo'ylab ishlaydi). API so'rovlari uchun EMAS.
ServiceSessionLocal = async_sessionmaker(engine, expire_on_commit=False, info={"rls_bypass": True})


class Base(DeclarativeBase):
    pass


RLS_ORG = "rls_org"        # Session.info kaliti: joriy tashkilot (UUID | None)
RLS_BYPASS = "rls_bypass"  # Session.info kaliti: True = tenant filtrisiz (xizmat jarayonlari, Super Admin)


def apply_rls_context(session, connection) -> None:
    """Har YANGI tranzaksiya boshida PostgreSQL sessiya sozlamalarini o'rnatadi (set_config(..., true) = tranzaksiya doirasida).
    commit'dan keyin boshlangan tranzaksiyada ham tenant yo'qolmaydi. SQLite'da hech narsa qilmaydi."""
    if connection.dialect.name != "postgresql":
        return
    if session.info.get(RLS_BYPASS):
        connection.execute(text("SELECT set_config('app.bypass_rls', 'on', true), set_config('app.current_org', '', true)"))
        return
    org = session.info.get(RLS_ORG)
    connection.execute(text("SELECT set_config('app.bypass_rls', 'off', true), set_config('app.current_org', :v, true)"),
                       {"v": str(org) if org else ""})


from sqlalchemy import event  # noqa: E402
from sqlalchemy.orm import Session as _SyncSession  # noqa: E402


@event.listens_for(_SyncSession, "after_begin")
def _rls_after_begin(session, transaction, connection) -> None:  # noqa: ANN001
    apply_rls_context(session, connection)


async def set_tenant(session: AsyncSession, org_id: UUID | None, *, bypass: bool = False) -> None:
    """Sessiyaning RLS kontekstini belgilaydi. Keyingi barcha tranzaksiyalarda (commit'dan keyin ham) amal qiladi;
    tranzaksiya allaqachon boshlangan bo'lsa, darhol ham qo'llanadi. `bypass=True` faqat ishonchli kod uchun (Super Admin, xizmatlar)."""
    session.info[RLS_ORG] = org_id
    session.info[RLS_BYPASS] = bypass
    if session.bind is not None and session.bind.dialect.name == "postgresql" and session.in_transaction():
        await session.run_sync(lambda s: apply_rls_context(s, s.connection()))


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
