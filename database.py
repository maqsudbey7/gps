from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from config import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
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
