import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class FuelSensor(Base):
    """Transportning yoqilg'i datchigi sozlamasi: manba (GPS nuqtasidagi IO kaliti), kalibrovka jadvali va chegaralar.
    Kalibrovka bo'sh bo'lsa faqat XOM qiymat ko'rsatiladi (litr emas)."""
    __tablename__ = "fuel_sensors"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"), unique=True)
    source: Mapped[str] = mapped_column(String(20))                       # masalan "io_9"
    tank_capacity_l: Mapped[float | None] = mapped_column(Float)
    calibration: Mapped[list] = mapped_column(JSON().with_variant(JSONB(), "postgresql"), default=list)   # [[xom, litr], ...]
    smoothing: Mapped[int] = mapped_column(Integer, default=5)            # medianali silliqlash oynasi (nuqta)
    refuel_min_l: Mapped[float] = mapped_column(Float, default=8.0)
    drain_min_l: Mapped[float] = mapped_column(Float, default=10.0)
    norm_l_per_100km: Mapped[float | None] = mapped_column(Float)         # me'yoriy sarf (ixtiyoriy); ortiqcha sarfni aniqlash uchun
    overuse_pct: Mapped[float] = mapped_column(Float, default=30.0)       # me'yordan necha % ortiq bo'lsa signal
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
