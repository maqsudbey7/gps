"""Asyncio TCP server: har protokol uchun alohida port, har ulanish uchun alohida Session.

Himoyalar: bufer limiti (adapterda), bo'sh turish timeouti, ulanish boshiga kadr tezligi limiti,
noma'lum IMEI urinishlari uchun IP bloklash, bir IMEI uchun bitta faol ulanish (yangisi eskisini almashtiradi).
UDP HOZIRCHA QO'LLAB-QUVVATLANMAYDI.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Callable

from gps_gateway.ingest import DeviceInfo, IngestService
from gps_gateway.protocols.base import Heartbeat, Invalid, Login, Positions, ProtocolAdapter

log = logging.getLogger(__name__)


class AbuseGuard:
    """IP bo'yicha muvaffaqiyatsiz autentifikatsiyalarni sanaydi va vaqtincha bloklaydi."""

    def __init__(self, max_failures: int, block_seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.max, self.block, self.clock = max_failures, block_seconds, clock
        self.failures: dict[str, int] = {}
        self.blocked_until: dict[str, float] = {}

    def is_blocked(self, ip: str) -> bool:
        until = self.blocked_until.get(ip)
        if until is None:
            return False
        if self.clock() >= until:
            del self.blocked_until[ip]
            self.failures.pop(ip, None)
            return False
        return True

    def failure(self, ip: str) -> None:
        self.failures[ip] = self.failures.get(ip, 0) + 1
        if self.failures[ip] >= self.max:
            self.blocked_until[ip] = self.clock() + self.block

    def success(self, ip: str) -> None:
        self.failures.pop(ip, None)


class RateLimiter:
    """Token bucket: soniyasiga `rate` kadr, burst = rate."""

    def __init__(self, rate: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.rate, self.tokens, self.clock, self.last = rate, rate, clock, clock()

    def allow(self) -> bool:
        now = self.clock()
        self.tokens = min(self.rate, self.tokens + (now - self.last) * self.rate)
        self.last = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


class GatewayServer:
    def __init__(self, adapter: ProtocolAdapter, ingest: IngestService, *, idle_timeout: float = 300,
                 max_frames_per_s: float = 100, guard: AbuseGuard | None = None, login_timeout: float = 30,
                 max_connections: int = 20000, max_per_ip: int = 1000) -> None:
        self.login_timeout, self.max_connections, self.max_per_ip = login_timeout, max_connections, max_per_ip
        self.active = 0
        self.per_ip: dict[str, int] = {}
        self.adapter, self.ingest = adapter, ingest
        self.idle_timeout, self.max_fps = idle_timeout, max_frames_per_s
        self.guard = guard or AbuseGuard(5, 600)
        self.connections: dict[str, asyncio.StreamWriter] = {}
        self.server: asyncio.AbstractServer | None = None
        self.stats = {"connections": 0, "frames": 0, "rejected_logins": 0, "rejected_limit": 0, "login_timeouts": 0}

    async def start(self, host: str, port: int) -> int:
        self.server = await asyncio.start_server(self._handle, host, port)
        return self.server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self.server:
            self.server.close()
            for w in list(self.connections.values()):
                w.close()
            await self.server.wait_closed()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername") or ("?", 0)
        ip = peer[0]
        remote = f"{peer[0]}:{peer[1]}"
        name = self.adapter.name
        if self.guard.is_blocked(ip):
            writer.close()
            return
        if self.active >= self.max_connections or self.per_ip.get(ip, 0) >= self.max_per_ip:
            self.stats["rejected_limit"] += 1          # ulanishlar limiti: javobsiz yopamiz (resurs tejash)
            writer.close()
            return
        self.active += 1
        self.per_ip[ip] = self.per_ip.get(ip, 0) + 1
        self.stats["connections"] += 1
        session = self.adapter.new_session()
        limiter = RateLimiter(self.max_fps)
        dev: DeviceInfo | None = None
        try:
            while True:
                try:
                    # login qilmagan ulanish uchun qisqa timeout, login qilingandan keyin odatiy bo'sh turish timeouti
                    data = await asyncio.wait_for(reader.read(4096), self.idle_timeout if dev is not None else min(self.idle_timeout, self.login_timeout))
                except asyncio.TimeoutError:
                    if dev is None:
                        self.stats["login_timeouts"] += 1
                    break  # bo'sh turish timeouti
                if not data:
                    break
                for action in session.data_received(data):
                    self.stats["frames"] += 1
                    if not limiter.allow():
                        await self.ingest.log_packet(session.imei, name, remote, b"", "rate_limited")
                        return
                    if isinstance(action, Login):
                        info, why = await self.ingest.authenticate(action.imei, name)
                        if info is None:
                            self.guard.failure(ip)
                            self.stats["rejected_logins"] += 1
                            await self.ingest.log_packet(action.imei, name, remote, action.imei.encode(), why)
                            writer.write(session.login_response(False, action.token))
                            await writer.drain()
                            return
                        self.guard.success(ip)
                        dev = info
                        old = self.connections.get(info.imei)
                        if old is not None and old is not writer:
                            old.close()  # qayta ulanish: eski (osilib qolgan) ulanishni almashtiramiz
                        self.connections[info.imei] = writer
                        writer.write(session.login_response(True, action.token))
                        await writer.drain()
                    elif isinstance(action, Positions):
                        if dev is None:
                            return  # login qilinmagan
                        ack, result = await self.ingest.handle_positions(dev, action.positions)
                        await self.ingest.log_packet(dev.imei, name, remote, action.raw, result)
                        reply = action.reply if (action.reply and ack) else session.positions_response(ack, action.token)
                        if reply:
                            writer.write(reply)
                            await writer.drain()
                    elif isinstance(action, Heartbeat):
                        if dev is None:
                            return
                        await self.ingest.touch(dev, ignition=action.ignition, alarm=action.alarm)
                        await self.ingest.log_packet(dev.imei, name, remote, action.raw, "ok")
                        if action.reply:
                            writer.write(action.reply)
                            await writer.drain()
                    elif isinstance(action, Invalid):
                        await self.ingest.log_packet(session.imei, name, remote, action.raw, action.reason)
                        if action.reply:
                            writer.write(action.reply)
                            await writer.drain()
                        if action.fatal:
                            if dev is None:
                                self.guard.failure(ip)
                            return
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        except Exception:
            log.exception("ulanish xatosi %s", remote)
        finally:
            self.active -= 1
            self.per_ip[ip] = self.per_ip.get(ip, 1) - 1
            if self.per_ip[ip] <= 0:
                self.per_ip.pop(ip, None)
            if dev and self.connections.get(dev.imei) is writer:
                del self.connections[dev.imei]
            writer.close()
