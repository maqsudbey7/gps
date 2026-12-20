from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from dependencies import require_permission
from models import User
from services import dashboard

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("")
async def get_dashboard(user: User = Depends(require_permission("live.read")),
                        session: AsyncSession = Depends(get_session)):
    return await dashboard.summary(session, user.organization_id, user_id=user.id)  # super_admin: hamma tashkilot
