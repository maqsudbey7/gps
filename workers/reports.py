"""Hisobot ishchisi: navbatdagi ishlarni bajaradi, eski fayllarni tozalaydi. Ishga tushirish: python -m workers.reports"""
import asyncio
import logging

from logging_config import setup_logging

from database import ServiceSessionLocal as SessionLocal   # xizmat: RLS filtrisiz
from services import report_jobs

log = logging.getLogger("reports-worker")
POLL_S = 3
CLEANUP_EVERY_S = 3600


async def loop(session_factory=SessionLocal, poll: float = POLL_S) -> None:
    n = await report_jobs.recover_stuck(session_factory)
    if n:
        log.warning("%d ta qotib qolgan hisobot ishi 'failed' qilindi", n)
    since_cleanup = CLEANUP_EVERY_S
    while True:
        try:
            await report_jobs.process_queued(session_factory)
            since_cleanup += poll
            if since_cleanup >= CLEANUP_EVERY_S:
                since_cleanup = 0
                removed = await report_jobs.cleanup_expired(session_factory)
                if removed:
                    log.info("%d ta eskirgan hisobot fayli o'chirildi", removed)
        except Exception:
            log.exception("hisobot ishchisi xatosi")
        await asyncio.sleep(poll)


if __name__ == "__main__":
    setup_logging()
    asyncio.run(loop())
