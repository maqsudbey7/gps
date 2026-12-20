"""Davriy ishchi: offline/uzoq to'xtash tekshiruvi va tashqi kanallar orqali yetkazish. Ishga tushirish: python -m workers.monitor"""
import asyncio
import logging

from logging_config import setup_logging

from database import ServiceSessionLocal as SessionLocal   # xizmat: RLS filtrisiz
from services import delivery, trips
from services.events import EventEngine

log = logging.getLogger("monitor")
INTERVAL_S = 30


async def tick(engine: EventEngine) -> dict:
    stats = await engine.run_monitor()
    stats.update(await delivery.deliver_pending(SessionLocal, engine.transports))
    return stats


TRIPS_EVERY_S = 60


async def loop(engine: EventEngine, interval: float = INTERVAL_S) -> None:
    since_trips = TRIPS_EVERY_S
    while True:
        try:
            since_trips += interval
            if since_trips >= TRIPS_EVERY_S:       # dashboard uchun bugungi safarlar (GET so'rovi yozmasligi uchun shu yerda quriladi)
                since_trips = 0
                await trips.build_recent(SessionLocal)
            s = await tick(engine)
            if any(s.values()):
                log.info("monitor: %s", s)
        except Exception:
            log.exception("monitor xatosi")
        await asyncio.sleep(interval)


async def run() -> None:
    setup_logging()
    engine = EventEngine(SessionLocal)
    log.info("monitor ishga tushdi (kanallar: %s)", ", ".join(engine.transports) or "faqat web")
    await loop(engine)


if __name__ == "__main__":
    asyncio.run(run())
