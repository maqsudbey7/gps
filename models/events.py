import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from database import Base

TS = DateTime(timezone=True)
JSONType = JSON().with_variant(JSONB(), "postgresql")


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _org() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("organizations.id"), index=True)


class Geofence(Base):
    __tablename__ = "geofences"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    shape: Mapped[str] = mapped_column(String(10))                    # circle | polygon
    center_lat: Mapped[float | None] = mapped_column(Float)
    center_lon: Mapped[float | None] = mapped_column(Float)
    radius_m: Mapped[float | None] = mapped_column(Float)
    polygon: Mapped[list | None] = mapped_column(JSONType)            # [[lat, lon], ...]
    all_vehicles: Mapped[bool] = mapped_column(Boolean, default=False)
    hysteresis_m: Mapped[float] = mapped_column(Float, default=20.0)  # chegaradan shuncha ichkariga/tashqariga o'tmaguncha holat o'zgarmaydi
    confirm_points: Mapped[int] = mapped_column(Integer, default=2)   # ketma-ket shuncha nuqta tasdiqlashi kerak
    schedule: Mapped[dict | None] = mapped_column(JSONType)           # {"days":[0..6], "from":"HH:MM", "to":"HH:MM"} (Toshkent)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    archived_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class GeofenceVehicle(Base):
    __tablename__ = "geofence_vehicles"
    geofence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("geofences.id"), primary_key=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"), primary_key=True)
    organization_id: Mapped[uuid.UUID] = _org()


class GeofenceState(Base):
    """(geozona, transport) uchun joriy holat va tasdiqlanmagan o'tish."""
    __tablename__ = "geofence_states"
    geofence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("geofences.id"), primary_key=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"), primary_key=True)
    organization_id: Mapped[uuid.UUID] = _org()
    inside: Mapped[bool] = mapped_column(Boolean)
    since: Mapped[datetime] = mapped_column(TS)
    pending_inside: Mapped[bool | None] = mapped_column(Boolean)
    pending_count: Mapped[int] = mapped_column(Integer, default=0)
    pending_first_at: Mapped[datetime | None] = mapped_column(TS)
    pending_lat: Mapped[float | None] = mapped_column(Float)
    pending_lon: Mapped[float | None] = mapped_column(Float)
    last_point_at: Mapped[datetime | None] = mapped_column(TS)


class GeofenceEvent(Base):
    __tablename__ = "geofence_events"
    __table_args__ = (Index("ix_gfe_geofence_at", "geofence_id", "at"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    geofence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("geofences.id"))
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"))
    kind: Mapped[str] = mapped_column(String(10))                     # enter | exit
    at: Mapped[datetime] = mapped_column(TS)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    duration_s: Mapped[int | None] = mapped_column(Integer)           # exit'da: zonada o'tkazgan vaqt
    in_schedule: Mapped[bool] = mapped_column(Boolean, default=True)


class Event(Base):
    """Umumiy transport hodisalari (tezlik, kalit, offline va h.k.)."""
    __tablename__ = "events"
    __table_args__ = (Index("ix_events_org_at", "organization_id", "at"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"))
    kind: Mapped[str] = mapped_column(String(30))
    at: Mapped[datetime] = mapped_column(TS)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    data: Mapped[dict | None] = mapped_column(JSONType)


class NotificationRule(Base):
    __tablename__ = "notification_rules"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    params: Mapped[dict] = mapped_column(JSONType, default=dict)
    channels: Mapped[list] = mapped_column(JSONType, default=list)    # web | email | telegram | sms
    roles: Mapped[list] = mapped_column(JSONType, default=list)       # qabul qiluvchi rollar
    vehicle_ids: Mapped[list] = mapped_column(JSONType, default=list)  # bo'sh = barcha transport
    cooldown_s: Mapped[int] = mapped_column(Integer, default=300)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notif_user_created", "user_id", "created_at"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    rule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("notification_rules.id"))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"))
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    event_at: Mapped[datetime] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(TS)


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (UniqueConstraint("notification_id", "channel"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org()
    notification_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("notifications.id"), index=True)
    channel: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10))                   # pending | sent | failed | skipped
    detail: Mapped[str | None] = mapped_column(String(300))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(TS)
    sent_at: Mapped[datetime | None] = mapped_column(TS)
