import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from config import settings
from logging_config import setup_logging
from database import ServiceSessionLocal, SessionLocal
from routers import (admin, fuel as fuel_router, analytics, auth, dashboard, devices, drivers, geofences, health, live, notifications, reports, trips,
                     users, vehicles)
from services.live import MemoryBus, RedisBus


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Gateway alohida jarayon bo'lgani uchun productionda Redis shart; LIVE_BUS=memory faqat dev/test uchun.
    if not hasattr(app.state, "bus"):
        app.state.bus = MemoryBus() if settings.live_bus == "memory" else RedisBus(settings.redis_url)
    servers = []
    monitor_task = reports_task = None
    if settings.embedded_gateway:
        if settings.app_env != "development" and not settings.small_deploy:
            raise RuntimeError("EMBEDDED_GATEWAY faqat development yoki SMALL_DEPLOY=1 uchun")
        from gps_gateway.ingest import IngestService
        from gps_gateway.main import start_servers
        from services.events import EventEngine
        engine = EventEngine(ServiceSessionLocal, cache_ttl=10.0)
        servers = await start_servers(IngestService(ServiceSessionLocal, app.state.bus, events=engine, buffered_log=True))
        from workers.monitor import loop as monitor_loop   # dev: monitor ham shu jarayonda
        monitor_task = asyncio.create_task(monitor_loop(engine, 5))
        from workers.reports import loop as reports_loop
        reports_task = asyncio.create_task(reports_loop(ServiceSessionLocal, 1))
    yield
    for task in (monitor_task, reports_task):
        if task:
            task.cancel()
    for srv in servers:
        await srv.stop()
    await app.state.bus.close()


setup_logging()
app = FastAPI(title="NAVOI GPS EXPORT", version="0.3.0", docs_url="/api/docs", openapi_url="/api/openapi.json",
              lifespan=lifespan)


@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Cache-Control", "no-store")          # API javoblari (token, shaxsiy ma'lumot) keshlanmasin
    return resp


# Lifespan ishga tushmagan holatda (testlar) ham ishlashi uchun standart qiymatlar:
app.state.session_factory = SessionLocal
app.state.live_connections = {}
app.state.live_ping_interval = 30

for r in (health.router, auth.router, users.router, dashboard.router, vehicles.router, drivers.router,
          devices.router, live.router, trips.router, geofences.router, notifications.router, reports.router, analytics.router, fuel_router.router, admin.router):
    app.include_router(r, prefix="/api/v1")
