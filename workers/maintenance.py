"""Texnik xizmat ishchisi: oylik partitsiyalarni oldindan yaratish, eski xom paket logini tozalash, (ixtiyoriy) eski GPS partitsiyalarni tashlash.
Ishga tushirish: python -m workers.maintenance"""
import asyncio
import logging

from database import ServiceSessionLocal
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


async def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log.info("maintenance ishchisi ishga tushdi")
    await loop()


if __name__ == "__main__":
    asyncio.run(run())
