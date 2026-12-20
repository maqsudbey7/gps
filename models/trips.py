import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from database import Base

TS = DateTime(timezone=True)


class Trip(Base):
    """Aniqlangan safar. Kun chegarasi: Asia/Tashkent yarim tuni (safar ikkiga bo'linadi)."""
    __tablename__ = "trips"
    __table_args__ = (Index("ix_trips_vehicle_start", "vehicle_id", "started_at"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"))
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("drivers.id"))
    day: Mapped[date] = mapped_column(Date)
    started_at: Mapped[datetime] = mapped_column(TS)
    ended_at: Mapped[datetime] = mapped_column(TS)
    start_lat: Mapped[float] = mapped_column(Float)
    start_lon: Mapped[float] = mapped_column(Float)
    end_lat: Mapped[float] = mapped_column(Float)
    end_lon: Mapped[float] = mapped_column(Float)
    distance_km: Mapped[float] = mapped_column(Float)
    duration_s: Mapped[int] = mapped_column(Integer)
    moving_s: Mapped[int] = mapped_column(Integer)
    max_speed_kmh: Mapped[float | None] = mapped_column(Float)
    avg_speed_kmh: Mapped[float | None] = mapped_column(Float)   # masofa / harakatlanish vaqti
    stops_count: Mapped[int] = mapped_column(Integer, default=0)  # safar ichidagi qisqa to'xtashlar
    in_progress: Mapped[bool] = mapped_column(Boolean, default=False)
    incomplete: Mapped[bool] = mapped_column(Boolean, default=False)  # ma'lumotda uzilish tufayli to'liq emas
    point_count: Mapped[int] = mapped_column(Integer, default=0)
    computed_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class Stop(Base):
    """Safarlar orasidagi uzoq to'xtash (>= min_stop_seconds)."""
    __tablename__ = "stops"
    __table_args__ = (Index("ix_stops_vehicle_arrived", "vehicle_id", "arrived_at"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"))
    day: Mapped[date] = mapped_column(Date)
    arrived_at: Mapped[datetime] = mapped_column(TS)
    departed_at: Mapped[datetime | None] = mapped_column(TS)  # None = hozir ham turibdi
    duration_s: Mapped[int] = mapped_column(Integer)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    ignition_on: Mapped[bool | None] = mapped_column(Boolean)  # to'xtash paytida dvigatel ishlaganmi (ma'lum bo'lsa)


class TripBuild(Base):
    """Qaysi (transport, kun) uchun safarlar qachon va qaysi qoidalar bilan hisoblangan."""
    __tablename__ = "trip_builds"
    __table_args__ = (UniqueConstraint("vehicle_id", "day"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"))
    day: Mapped[date] = mapped_column(Date)
    built_at: Mapped[datetime] = mapped_column(TS)
    rules_hash: Mapped[str] = mapped_column(String(16))
