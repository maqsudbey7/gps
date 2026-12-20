"""Oddiy sirpanuvchi oyna tezlik cheklovi (bitta jarayon xotirasida). Ko'p jarayonli productionda Redis'ga o'tkaziladi."""
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from dependencies import client_ip


class SlidingWindow:
    def __init__(self, limit: int, window_s: float, clock=time.monotonic) -> None:
        self.limit, self.window, self.clock = limit, window_s, clock
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = self.clock()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        if len(self.hits) > 50_000:            # xotira to'lib ketmasligi uchun eskirgan kalitlarni tozalaymiz
            for k in [k for k, v in self.hits.items() if not v or now - v[-1] > self.window]:
                self.hits.pop(k, None)
        return True


login_limiter = SlidingWindow(limit=20, window_s=60)
sensitive_limiter = SlidingWindow(limit=10, window_s=60)

from config import settings  # noqa: E402


async def limit_login(request: Request) -> None:
    if settings.login_rate_limit_per_min <= 0:
        return
    login_limiter.limit = settings.login_rate_limit_per_min
    ip = client_ip(request) or "?"
    if not login_limiter.allow(ip):
        raise HTTPException(429, "Juda ko'p urinish. Bir daqiqadan keyin qayta urinib ko'ring", headers={"Retry-After": "60"})


async def limit_sensitive(request: Request) -> None:
    """Parol tiklash, MFA tasdiqlash kabi suiiste'mol qilinadigan endpointlar uchun."""
    if settings.sensitive_rate_limit_per_min <= 0:
        return
    sensitive_limiter.limit = settings.sensitive_rate_limit_per_min
    if not sensitive_limiter.allow(f"{request.url.path}|{client_ip(request) or '?'}"):
        raise HTTPException(429, "Juda ko'p urinish. Bir daqiqadan keyin qayta urinib ko'ring", headers={"Retry-After": "60"})
