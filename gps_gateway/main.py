"""Gateway'ni ishga tushirish:  python -m gps_gateway.main"""
from __future__ import annotations

import asyncio
import json
import logging

from logging_config import setup_logging

from config import settings
from database import ServiceSessionLocal as SessionLocal   # xizmat: RLS filtrisiz
from gps_gateway.ingest import IngestService
from services.events import EventEngine
from gps_gateway.protocols.concox import ConcoxAdapter
from gps_gateway.protocols.queclink import QueclinkAdapter
from gps_gateway.protocols.sinotrack import SinotrackAdapter
from gps_gateway.protocols.teltonika import TeltonikaAdapter
from gps_gateway.server import AbuseGuard, GatewayServer

log = logging.getLogger("gateway")

ADAPTERS = {"teltonika": (TeltonikaAdapter, "teltonika_port"), "concox": (ConcoxAdapter, "concox_port"),
            "queclink": (QueclinkAdapter, "queclink_port"), "sinotrack": (SinotrackAdapter, "sinotrack_port")}
# Hujjat yo'qligi sababli YOZILMAGAN adapterlar:
NOT_IMPLEMENTED: list[str] = []   # UDP va Teltonika Codec 16 ham yozilmagan


class RedisPublisher:
    """Jonli pozitsiyalarni Redis kanaliga yuboradi (live:<org_id>); WebSocket qatlami shuni tinglaydi."""

    def __init__(self, url: str) -> None:
        import redis.asyncio as redis
        self.r = redis.from_url(url)

    async def publish(self, org_id: str, payload: dict) -> None:
        await self.r.publish(f"live:{org_id}", json.dumps(payload))


async def start_servers(ingest: IngestService) -> list[GatewayServer]:
    servers = []
    for name in [n.strip() for n in settings.gateway_enabled_protocols.split(",") if n.strip()]:
        if name not in ADAPTERS:
            log.warning("'%s' adapteri yozilmagan (protokol hujjati yo'q), o'tkazib yuborildi", name)
            continue
        cls, port_attr = ADAPTERS[name]
        adapter = cls()
        guard = AbuseGuard(settings.gateway_max_auth_failures, settings.gateway_block_minutes * 60)
        srv = GatewayServer(adapter, ingest, idle_timeout=settings.gateway_idle_timeout_s,
                            max_frames_per_s=settings.gateway_max_frames_per_s, guard=guard,
                            login_timeout=settings.gateway_login_timeout_s, max_connections=settings.gateway_max_connections,
                            max_per_ip=settings.gateway_max_connections_per_ip)
        port = await srv.start(settings.gateway_host, getattr(settings, port_attr))
        log.info("%s adapteri :%d portda (verified=%s)", name, port, adapter.verified)
        servers.append(srv)
    return servers


async def run() -> None:
    setup_logging()
    servers = await start_servers(IngestService(SessionLocal, RedisPublisher(settings.redis_url), events=EventEngine(SessionLocal, cache_ttl=10.0), buffered_log=True))
    if not servers:
        raise SystemExit("Hech bir adapter ishga tushmadi")
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(run())
