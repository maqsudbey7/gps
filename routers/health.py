from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_session

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live():
    return {"status": "ok"}


@router.get("/ready")
async def ready(session: AsyncSession = Depends(get_session)):
    try:
        await session.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "Ma'lumotlar bazasi mavjud emas")
    if settings.live_bus == "redis":                      # jonli xarita Redis'siz ishlamaydi: tayyor emas
        try:
            import redis.asyncio as redis
            r = redis.from_url(settings.redis_url)
            try:
                await r.ping()
            finally:
                await r.aclose()
        except Exception:
            raise HTTPException(503, "Redis mavjud emas")
    return {"status": "ready"}
