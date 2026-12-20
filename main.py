import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from config import settings
from database import SessionLocal
from routers import auth, dashboard, devices, drivers, geofences, health, live, notifications, sim_cards, trips, users, vehicles
from services.live import MemoryBus, RedisBus


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Gateway alohida jarayon bo'lgani uchun productionda Redis shart; LIVE_BUS=memory faqat dev/test uchun.
    if not hasattr(app.state, "bus"):
        app.state.bus = MemoryBus() if settings.live_bus == "memory" else RedisBus(settings.redis_url)
    servers = []
    monitor_task = None
    if settings.embedded_gateway:
        if settings.app_env != "development":
            raise RuntimeError("EMBEDDED_GATEWAY faqat development uchun")
        from gps_gateway.ingest import IngestService
        from gps_gateway.main import start_servers
        from services.events import EventEngine
        engine = EventEngine(SessionLocal)
        servers = await start_servers(IngestService(SessionLocal, app.state.bus, events=engine))
        from workers.monitor import loop as monitor_loop   # dev: monitor ham shu jarayonda
        monitor_task = asyncio.create_task(monitor_loop(engine, 5))
    yield
    if monitor_task:
        monitor_task.cancel()
    for srv in servers:
        await srv.stop()
    await app.state.bus.close()


app = FastAPI(title="NAVOI GPS EXPORT", version="0.3.0", docs_url="/api/docs", openapi_url="/api/openapi.json",
              lifespan=lifespan)
# Lifespan ishga tushmagan holatda (testlar) ham ishlashi uchun standart qiymatlar:
app.state.session_factory = SessionLocal
app.state.live_connections = {}
app.state.live_ping_interval = 30

for r in (health.router, auth.router, users.router, dashboard.router, vehicles.router, drivers.router,
          devices.router, sim_cards.router, live.router, trips.router, geofences.router, notifications.router):
    app.include_router(r, prefix="/api/v1")
