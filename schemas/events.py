import re
import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from schemas.common import UtcDt
from services.geometry import polygon_area_m2, polygon_self_intersects
from services.notify_kinds import CHANNELS

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class Schedule(BaseModel):
    days: list[int] | None = None          # 0=Dushanba .. 6=Yakshanba; None = har kuni
    from_: str = Field("00:00", alias="from")
    to: str = "23:59"
    model_config = {"populate_by_name": True}

    @model_validator(mode="after")
    def _check(self):
        if self.days is not None and (not self.days or any(d < 0 or d > 6 for d in self.days)):
            raise ValueError("days: 0–6 oralig'idagi kunlar ro'yxati bo'lishi kerak")
        if not HHMM.match(self.from_) or not HHMM.match(self.to):
            raise ValueError("Vaqt HH:MM ko'rinishida bo'lishi kerak")
        return self

    def dump(self) -> dict:
        return {"days": sorted(set(self.days)) if self.days is not None else None, "from": self.from_, "to": self.to}


class GeofenceBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(None, max_length=1000)
    shape: Literal["circle", "polygon"]
    center_lat: float | None = Field(None, ge=-90, le=90)
    center_lon: float | None = Field(None, ge=-180, le=180)
    radius_m: float | None = Field(None, ge=10, le=100_000)
    polygon: list[list[float]] | None = None
    all_vehicles: bool = False
    vehicle_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    hysteresis_m: float = Field(20.0, ge=0, le=500)
    confirm_points: int = Field(2, ge=1, le=10)
    schedule: Schedule | None = None
    active: bool = True

    @field_validator("polygon")
    @classmethod
    def _poly(cls, v):
        if v is None:
            return v
        if not (3 <= len(v) <= 500):
            raise ValueError("Ko'pburchak 3 dan 500 gacha uchdan iborat bo'lishi kerak")
        for p in v:
            if len(p) != 2 or not (-90 <= p[0] <= 90 and -180 <= p[1] <= 180):
                raise ValueError("Ko'pburchak uchi [lat, lon] bo'lishi va diapazonda bo'lishi kerak")
        return v

    @model_validator(mode="after")
    def _shape(self):
        if self.shape == "circle":
            if self.center_lat is None or self.center_lon is None or self.radius_m is None:
                raise ValueError("Doira uchun markaz va radius kerak")
            self.polygon = None
        else:
            if not self.polygon:
                raise ValueError("Ko'pburchak uchlari kerak")
            if polygon_self_intersects(self.polygon):
                raise ValueError("Ko'pburchak o'z-o'zini kesib o'tmasligi kerak")
            if polygon_area_m2(self.polygon) < 100:
                raise ValueError("Ko'pburchak yuzasi juda kichik (kamida 100 m²)")
            self.center_lat = self.center_lon = self.radius_m = None
        return self


class GeofenceCreate(GeofenceBase):
    pass


class GeofenceOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    name: str
    description: str | None
    shape: str
    center_lat: float | None
    center_lon: float | None
    radius_m: float | None
    polygon: list[list[float]] | None
    all_vehicles: bool
    hysteresis_m: float
    confirm_points: int
    schedule: dict | None
    active: bool
    archived_at: UtcDt | None
    vehicle_ids: list[uuid.UUID] = []


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str
    enabled: bool = True
    params: dict = Field(default_factory=dict)
    channels: list[str] = Field(default_factory=lambda: ["web"])
    roles: list[str] = Field(default_factory=lambda: ["org_admin", "manager", "dispatcher"])
    vehicle_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    cooldown_s: int = Field(300, ge=0, le=86_400)

    @field_validator("channels")
    @classmethod
    def _ch(cls, v):
        if not v or any(c not in CHANNELS for c in v):
            raise ValueError(f"Kanallar: {', '.join(CHANNELS)} dan bo'lishi kerak")
        return list(dict.fromkeys(v))

    @field_validator("roles")
    @classmethod
    def _roles(cls, v):
        allowed = {"org_admin", "manager", "dispatcher", "viewer"}
        if not v or any(r not in allowed for r in v):
            raise ValueError("Noto'g'ri rol")
        return list(dict.fromkeys(v))


class RulePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    enabled: bool | None = None
    params: dict | None = None
    channels: list[str] | None = None
    roles: list[str] | None = None
    vehicle_ids: list[uuid.UUID] | None = None
    cooldown_s: int | None = Field(None, ge=0, le=86_400)

    _ch = field_validator("channels")(RuleIn._ch.__func__)
    _roles = field_validator("roles")(RuleIn._roles.__func__)


class RuleOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    name: str
    kind: str
    enabled: bool
    params: dict
    channels: list[str]
    roles: list[str]
    vehicle_ids: list[str]
    cooldown_s: int


class NotificationOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    kind: str
    title: str
    body: str
    vehicle_id: uuid.UUID | None
    event_at: UtcDt
    created_at: UtcDt
    read_at: UtcDt | None


class TelegramIn(BaseModel):
    """Foydalanuvchining o'z bildirishnoma kanali sozlamalari (faqat berilgan maydonlar o'zgaradi)."""
    telegram_chat_id: str | None = None
    phone: str | None = None

    @field_validator("telegram_chat_id")
    @classmethod
    def _chat(cls, v):
        if v in (None, ""):
            return None
        v = v.strip()
        if not re.fullmatch(r"-?\d{5,20}", v):
            raise ValueError("Telegram chat ID raqamlardan iborat bo'lishi kerak")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v):
        if v in (None, ""):
            return None
        d = re.sub(r"[\s\-()]", "", v)
        d = d[1:] if d.startswith("+") else d
        if not re.fullmatch(r"998\d{9}", d):
            raise ValueError("Telefon raqami 998XXXXXXXXX ko'rinishida bo'lishi kerak (masalan +998901234567)")
        return d


class DateRange(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
