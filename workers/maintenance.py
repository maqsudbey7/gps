"""Texnik xizmat ishchisi: oylik partitsiyalarni oldindan yaratish, eski xom paket logini tozalash, (ixtiyoriy) eski GPS partitsiyalarni tashlash.
Ishga tushirish: python -m workers.maintenance"""
import asyncio
import logging

from database import ServiceSessionLocal
from logging_config import setup_logging
from services import retention

log = logging.getLogger("maintenance")
INTERVAL_S = 6 * 3600


async def loop(session_factory=ServiceSessionLocal, interval: float = INTERVAL_S) -> None:
    while True:
        try:
            stats = await retention.run_maintenance(session_factory)
            if any(stats.values()):
                log.info("maintenance: %s", stats)
        except Exception:
            log.exception("maintenance xatosi")
        await asyncio.sleep(interval)


def _factory():
    """DDL uchun alohida (jadval egasi) rol bo'lsa shu bilan ulanadi; bypass sessiya (RLS filtrisiz)."""
    from config import settings
    if not settings.maintenance_database_url:
        return ServiceSessionLocal
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    return async_sessionmaker(create_async_engine(settings.maintenance_database_url, pool_pre_ping=True), expire_on_commit=False, info={"rls_bypass": True})


async def run() -> None:
    setup_logging()
    log.info("maintenance ishchisi ishga tushdi")
    await loop(_factory())


if __name__ == "__main__":
    asyncio.run(run())
