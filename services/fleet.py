import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models import Driver, DriverAssignment, User, Vehicle


def org_of(user: User) -> uuid.UUID:
    """Transport/haydovchi amallari tashkilot kontekstini talab qiladi (Super Admin paneli PHASE 12)."""
    if user.organization_id is None:
        raise HTTPException(400, "Bu amal tashkilot foydalanuvchisi uchun")
    return user.organization_id


async def paginate(session: AsyncSession, query, page: int, page_size: int):
    total = (await session.execute(select(func.count()).select_from(query.order_by(None).subquery()))).scalar_one()
    rows = (await session.execute(query.limit(page_size).offset((page - 1) * page_size))).scalars().all()
    return rows, total


async def get_vehicle(session: AsyncSession, org: uuid.UUID, vid: uuid.UUID) -> Vehicle:
    v = await session.get(Vehicle, vid)
    if not v or v.organization_id != org:
        raise HTTPException(404, "Transport topilmadi")
    return v


async def get_driver(session: AsyncSession, org: uuid.UUID, did: uuid.UUID) -> Driver:
    d = await session.get(Driver, did)
    if not d or d.organization_id != org:
        raise HTTPException(404, "Haydovchi topilmadi")
    return d


async def commit_unique(session: AsyncSession, msg: str) -> None:
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, msg)


async def current_assignments(session: AsyncSession, org: uuid.UUID) -> list[DriverAssignment]:
    q = select(DriverAssignment).where(DriverAssignment.organization_id == org, DriverAssignment.valid_to.is_(None))
    return list((await session.execute(q)).scalars().all())


async def assign(session: AsyncSession, org: uuid.UUID, driver: Driver, vehicle: Vehicle) -> None:
    """Haydovchi bir vaqtda bitta transportda, transportda bir vaqtda bitta haydovchi. Eskilari tarixga yopiladi."""
    now = datetime.now(timezone.utc)
    for a in await current_assignments(session, org):
        if a.driver_id == driver.id and a.vehicle_id == vehicle.id:
            return  # allaqachon biriktirilgan
        if a.driver_id == driver.id or a.vehicle_id == vehicle.id:
            a.valid_to = now
    session.add(DriverAssignment(organization_id=org, driver_id=driver.id, vehicle_id=vehicle.id, valid_from=now))


async def flush_unique(session: AsyncSession, msg: str) -> None:
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, msg)
