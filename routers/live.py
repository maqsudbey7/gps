"""Jonli monitoring: REST snapshot va WebSocket oqimi.

WebSocket protokoli (token URL'da YUBORILMAYDI):
  klient -> {"type":"auth","token":"<access>"}                (10 soniya ichida)
  server -> {"type":"hello", "server_time", "online_max_minutes", "stale_max_minutes"}
  server -> {"type":"snapshot","vehicles":[...]}
  server -> {"type":"position", ...}                          (har yangi koordinatada)
  server -> {"type":"ping","server_time"}                     (har 30 s)
  yopilish kodlari: 4401 = autentifikatsiya/sessiya yaroqsiz yoki token muddati tugadi, 4403 = ruxsat yo'q,
                    4429 = ulanishlar limiti, 1009 = xabar juda katta.
"""
import asyncio
import json
import logging
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_session, set_tenant
from dependencies import require_permission, resolve_user
from models import User
from security.permissions import has_permission
from services import fleet, live

router = APIRouter(tags=["live"])
log = logging.getLogger(__name__)

AUTH_TIMEOUT_S = 10
PING_INTERVAL_S = 30
MAX_CLIENT_MSG = 4096
MAX_CONNECTIONS_PER_USER = 5


@router.get("/live/vehicles")
async def live_vehicles(status: str | None = Query(None, pattern="^(online|stale|offline)$"), q: str | None = None,
                        user: User = Depends(require_permission("live.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    items = await live.snapshot(session, org)
    if status:
        items = [i for i in items if i["status"] == status]
    if q:
        ql = q.strip().lower()
        items = [i for i in items if ql in (i["plate_number"] or "").lower() or ql in (i["name"] or "").lower()
                 or ql in (i["driver_name"] or "").lower()]
    return {"server_time": datetime.now(timezone.utc).isoformat(), "online_max_minutes": settings.online_max_minutes,
            "stale_max_minutes": settings.stale_max_minutes, "vehicles": items}


async def _send(ws: WebSocket, obj: dict) -> None:
    await ws.send_text(json.dumps(obj))


@router.websocket("/ws/live")
async def ws_live(ws: WebSocket):
    await ws.accept()
    state = ws.app.state
    sf = state.session_factory
    try:
        raw = await asyncio.wait_for(ws.receive_text(), AUTH_TIMEOUT_S)
        if len(raw) > MAX_CLIENT_MSG:
            await ws.close(1009)
            return
        msg = json.loads(raw)
        if msg.get("type") != "auth" or not isinstance(msg.get("token"), str):
            raise ValueError("auth kutilgan edi")
    except (asyncio.TimeoutError, ValueError, WebSocketDisconnect, TypeError):
        await _close(ws, 4401)
        return

    async with sf() as s:
        try:
            user, sid, claims = await resolve_user(s, msg["token"])
        except HTTPException:
            await _close(ws, 4401)
            return
        if not has_permission(user.role_code, "live.read") or user.organization_id is None:
            await _close(ws, 4403)
            return
        org, uid, role = user.organization_id, user.id, user.role_code

    counts = state.live_connections
    if counts.get(uid, 0) >= MAX_CONNECTIONS_PER_USER:
        await _close(ws, 4429)
        return
    counts[uid] = counts.get(uid, 0) + 1
    token_exp = float(claims["exp"])
    bus: live.LiveBus = state.bus

    async def revalidate() -> bool:
        if time.time() >= token_exp:
            return False
        async with sf() as s2:
            try:
                u, _, _ = await resolve_user(s2, msg["token"])
            except HTTPException:
                return False
            return u.role_code == role and u.organization_id == org

    async def forward() -> None:
        async for p in bus.subscribe(str(org)):
            if p.get("vehicle_id"):  # vehicle'siz qurilma xaritada yo'q
                await _send(ws, {"type": "position", **p})

    async def keepalive() -> None:
        while True:
            await asyncio.sleep(state.live_ping_interval)
            if not await revalidate():
                await _close(ws, 4401)
                return
            await _send(ws, {"type": "ping", "server_time": datetime.now(timezone.utc).isoformat()})

    async def reader() -> None:
        while True:
            m = await ws.receive_text()  # klient xabarlari e'tiborsiz; uzilishni aniqlash uchun
            if len(m) > MAX_CLIENT_MSG:
                await ws.close(1009)
                return

    tasks: list[asyncio.Task] = []
    try:
        # Avval obuna, keyin snapshot: oraliqdagi yangilanish yo'qolmaydi (klient gps_time bo'yicha takrorni tashlaydi)
        fwd = asyncio.create_task(forward())
        await asyncio.sleep(0)  # obuna boshlanishiga imkon
        tasks = [fwd, asyncio.create_task(keepalive()), asyncio.create_task(reader())]
        await _send(ws, {"type": "hello", "server_time": datetime.now(timezone.utc).isoformat(),
                         "online_max_minutes": settings.online_max_minutes, "stale_max_minutes": settings.stale_max_minutes})
        async with sf() as s3:
            await set_tenant(s3, org)
            vehicles = await live.snapshot(s3, org)
        await _send(ws, {"type": "snapshot", "vehicles": vehicles})
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            t.result()
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception:
        log.exception("ws/live xatosi")
    finally:
        for t in tasks:
            t.cancel()
        counts[uid] = max(0, counts.get(uid, 1) - 1)
        if not counts[uid]:
            counts.pop(uid, None)


async def _close(ws: WebSocket, code: int) -> None:
    try:
        await ws.close(code)
    except RuntimeError:
        pass
