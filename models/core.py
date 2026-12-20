"""Asosiy modellar (PHASE 2). Portativ turlar: PostgreSQL'da JSONB/UUID, testda SQLite."""
import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON, BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer,
    String, Text, UniqueConstraint, Uuid, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")
TS = DateTime(timezone=True)


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _org() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())


class Organization(Base, TimestampMixin):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(200), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | blocked
    settings: Mapped[dict] = mapped_column(JSONType, default=dict)


class Permission(Base):
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(80), primary_key=True)  # masalan: vehicles.write
    description: Mapped[str | None] = mapped_column(String(200))


class Role(Base):
    __tablename__ = "roles"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    # super_admin | org_admin | manager | dispatcher | viewer
    name: Mapped[str] = mapped_column(String(80))


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_code: Mapped[str] = mapped_column(ForeignKey("roles.code"), primary_key=True)
    permission_code: Mapped[str] = mapped_column(ForeignKey("permissions.code"), primary_key=True)


class User(Base, TimestampMixin):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    # Super Admin uchun organization_id NULL
    organization_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200))
    role_code: Mapped[str] = mapped_column(ForeignKey("roles.code"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(TS)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret: Mapped[str | None] = mapped_column(String(64))  # TODO: shifrlash (PHASE 13)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(32))


class SimCard(Base, TimestampMixin):
    __tablename__ = "sim_cards"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    iccid: Mapped[str | None] = mapped_column(String(25), unique=True)
    operator: Mapped[str | None] = mapped_column(String(50))
    tariff: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default="active")
    activated_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(TS)


class Vehicle(Base, TimestampMixin):
    __tablename__ = "vehicles"
    __table_args__ = (UniqueConstraint("organization_id", "plate_number"),)
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    plate_number: Mapped[str] = mapped_column(String(20))
    name: Mapped[str | None] = mapped_column(String(100))
    brand: Mapped[str | None] = mapped_column(String(50))
    model: Mapped[str | None] = mapped_column(String(50))
    year: Mapped[int | None] = mapped_column(Integer)
    vehicle_type: Mapped[str | None] = mapped_column(String(50))
    vin: Mapped[str | None] = mapped_column(String(17))
    odometer_km: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="active")
    note: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(TS)


class Driver(Base, TimestampMixin):
    __tablename__ = "drivers"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(20))
    license_number: Mapped[str | None] = mapped_column(String(50))
    license_expires_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="active")
    note: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(TS)


class Device(Base, TimestampMixin):
    __tablename__ = "devices"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    imei: Mapped[str] = mapped_column(String(20), unique=True)  # global unikal
    model: Mapped[str | None] = mapped_column(String(100))
    manufacturer: Mapped[str | None] = mapped_column(String(100))
    protocol: Mapped[str | None] = mapped_column(String(30))  # NOMA'LUM: buyurtmachidan
    firmware: Mapped[str | None] = mapped_column(String(50))
    config: Mapped[dict] = mapped_column(JSONType, default=dict)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"), unique=True)
    sim_card_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sim_cards.id"), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    last_seen_at: Mapped[datetime | None] = mapped_column(TS)
    last_lat: Mapped[float | None] = mapped_column(Float)
    last_lon: Mapped[float | None] = mapped_column(Float)
    last_gps_time: Mapped[datetime | None] = mapped_column(TS)
    last_speed_kmh: Mapped[float | None] = mapped_column(Float)
    last_heading: Mapped[float | None] = mapped_column(Float)
    last_ignition: Mapped[bool | None] = mapped_column(Boolean)
    last_satellites: Mapped[int | None] = mapped_column(Integer)
    stationary_since: Mapped[datetime | None] = mapped_column(TS)   # hozirgi turish boshlangan vaqt (tezlik < 3)
    event_state: Mapped[dict | None] = mapped_column(JSONType)       # hodisa detektorlari holati (tezlik, kalit, offline, ...)
    archived_at: Mapped[datetime | None] = mapped_column(TS)


class DeviceAssignment(Base):
    """Qurilma <-> transport biriktirish tarixi."""
    __tablename__ = "device_assignments"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"), index=True)
    valid_from: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    valid_to: Mapped[datetime | None] = mapped_column(TS)


class DriverAssignment(Base):
    """Haydovchi <-> transport biriktirish tarixi."""
    __tablename__ = "driver_assignments"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("drivers.id"), index=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"), index=True)
    valid_from: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    valid_to: Mapped[datetime | None] = mapped_column(TS)


class RawPacket(Base):
    """Xom paket logi (nosozlik tahlili). Retention qisqa."""
    __tablename__ = "raw_packets"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    received_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), index=True)
    remote_addr: Mapped[str | None] = mapped_column(String(64))
    protocol: Mapped[str | None] = mapped_column(String(30))
    imei: Mapped[str | None] = mapped_column(String(20), index=True)
    payload_hex: Mapped[str] = mapped_column(Text)
    result: Mapped[str] = mapped_column(String(20))  # ok|checksum_fail|malformed|duplicate|late|unknown_device


class GpsPoint(Base):
    """GPS nuqtasi. PostgreSQL'da gps_time bo'yicha oylik partition (migratsiyada)."""
    __tablename__ = "gps_points"
    __table_args__ = (Index("ix_gps_points_vehicle_time", "vehicle_id", "gps_time"),)
    # Tabiiy kalit: dublikatlar DB darajasida rad etiladi, partition kaliti PKga kiradi
    device_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    gps_time: Mapped[datetime] = mapped_column(TS, primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    received_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    speed_kmh: Mapped[float | None] = mapped_column(Float)
    heading: Mapped[float | None] = mapped_column(Float)
    altitude: Mapped[float | None] = mapped_column(Float)
    satellites: Mapped[int | None] = mapped_column(Integer)
    ignition: Mapped[bool | None] = mapped_column(Boolean)
    battery: Mapped[float | None] = mapped_column(Float)
    sensors: Mapped[dict | None] = mapped_column(JSONType)
    event_code: Mapped[str | None] = mapped_column(String(30))


class AuditLog(Base):
    """Append-only: PostgreSQL'da UPDATE/DELETE trigger bilan taqiqlanadi (migratsiya)."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), index=True)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    ip: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str | None] = mapped_column(String(80))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict | None] = mapped_column(JSONType)
    after: Mapped[dict | None] = mapped_column(JSONType)


class VehicleDocument(Base, TimestampMixin):
    """Texnik pasport, sug'urta, texnik ko'rik va h.k. (muddat nazorati uchun)."""
    __tablename__ = "vehicle_documents"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(30))  # passport | insurance | inspection | other
    number: Mapped[str | None] = mapped_column(String(60))
    issued_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)


class MaintenanceRecord(Base, TimestampMixin):
    __tablename__ = "maintenance_records"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _org()
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # service | repair
    performed_on: Mapped[date] = mapped_column(Date)
    odometer_km: Mapped[float | None] = mapped_column(Float)
    description: Mapped[str] = mapped_column(Text)
    cost: Mapped[float | None] = mapped_column(Float)
