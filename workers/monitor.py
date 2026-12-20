"""Davriy ishchi: offline/uzoq to'xtash tekshiruvi va tashqi kanallar orqali yetkazish. Ishga tushirish: python -m workers.monitor"""
import asyncio
import logging

from database import SessionLocal
from services import delivery
from services.events import EventEngine

log = logging.getLogger("monitor")
INTERVAL_S = 30


async def tick(engine: EventEngine) -> dict:
    stats = await engine.run_monitor()
    stats.update(await delivery.deliver_pending(SessionLocal, engine.transports))
    return stats


async def loop(engine: EventEngine, interval: float = INTERVAL_S) -> None:
    while True:
        try:
            s = await tick(engine)
            if any(s.values()):
                log.info("monitor: %s", s)
        except Exception:
            log.exception("monitor xatosi")
        await asyncio.sleep(interval)


async def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    engine = EventEngine(SessionLocal)
    log.info("monitor ishga tushdi (kanallar: %s)", ", ".join(engine.transports) or "faqat web")
    await loop(engine)


if __name__ == "__main__":
    asyncio.run(run())
