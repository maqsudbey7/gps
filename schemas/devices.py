import json
import re
import uuid
from datetime import date, datetime
from typing import Literal

from schemas.common import UtcDt
from pydantic import BaseModel, Field, field_validator, model_validator

Protocol = Literal["teltonika", "concox", "queclink", "sinotrack", "other"]
IMEI_RE = re.compile(r"^\d{15}$")


def _imei(v: str) -> str:
    v = re.sub(r"\s+", "", v)
    if not IMEI_RE.match(v):
        raise ValueError("IMEI 15 ta raqamdan iborat bo'lishi kerak")
    return v


def _config(v: dict | None) -> dict | None:
    if v is not None and len(json.dumps(v)) > 10_000:
        raise ValueError("Konfiguratsiya juda katta (10 KB dan oshmasin)")
    return v


class DeviceCreate(BaseModel):
    imei: str
    model: str | None = Field(None, max_length=100)
    manufacturer: str | None = Field(None, max_length=100)
    protocol: Protocol | None = None
    firmware: str | None = Field(None, max_length=50)
    config: dict = Field(default_factory=dict)
    sim_card_id: uuid.UUID | None = None

    _imei = field_validator("imei")(_imei)
    _config = field_validator("config")(_config)


class DeviceUpdate(BaseModel):
    model: str | None = Field(None, max_length=100)
    manufacturer: str | None = Field(None, max_length=100)
    protocol: Protocol | None = None
    firmware: str | None = Field(None, max_length=50)
    config: dict | None = None
    sim_card_id: uuid.UUID | None = None
    status: Literal["active", "inactive"] | None = None

    _config = field_validator("config")(_config)


class DeviceOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    imei: str
    model: str | None
    manufacturer: str | None
    protocol: str | None
    firmware: str | None
    config: dict
    status: str
    vehicle_id: uuid.UUID | None
    sim_card_id: uuid.UUID | None
    last_seen_at: UtcDt | None
    last_lat: float | None
    last_lon: float | None
    last_gps_time: UtcDt | None
    archived_at: UtcDt | None
    connection_status: str = "offline"  # online | stale | offline (hisoblanadi)
    vehicle_plate: str | None = None
    sim_phone: str | None = None


class AttachIn(BaseModel):
    vehicle_id: uuid.UUID


class DeviceAssignmentOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    device_id: uuid.UUID
    vehicle_id: uuid.UUID
    valid_from: UtcDt
    valid_to: UtcDt | None


class SimBase(BaseModel):
    phone: str
    iccid: str | None = None
    operator: str | None = Field(None, max_length=50)
    tariff: str | None = Field(None, max_length=100)
    status: Literal["active", "suspended", "inactive"] = "active"
    activated_on: date | None = None
    expires_on: date | None = None
    note: str | None = Field(None, max_length=1000)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        d = re.sub(r"[\s\-()]", "", v)
        if not re.fullmatch(r"\+?\d{9,15}", d):
            raise ValueError("Telefon raqami noto'g'ri")
        return d if d.startswith("+") else ("+" + d if len(d) == 12 and d.startswith("998") else d)

    @field_validator("iccid")
    @classmethod
    def _iccid(cls, v: str | None) -> str | None:
        if not v:
            return None
        v = re.sub(r"\s+", "", v)
        if not re.fullmatch(r"\d{18,20}", v):
            raise ValueError("ICCID 18–20 ta raqamdan iborat bo'lishi kerak")
        return v

    @model_validator(mode="after")
    def _dates(self):
        if self.activated_on and self.expires_on and self.expires_on < self.activated_on:
            raise ValueError("Amal qilish muddati aktivatsiya sanasidan oldin bo'lishi mumkin emas")
        return self


class SimCreate(SimBase):
    pass


class SimUpdate(BaseModel):
    phone: str | None = None
    iccid: str | None = None
    operator: str | None = None
    tariff: str | None = None
    status: Literal["active", "suspended", "inactive"] | None = None
    activated_on: date | None = None
    expires_on: date | None = None
    note: str | None = None

    _phone = field_validator("phone")(SimBase._phone.__func__)
    _iccid = field_validator("iccid")(SimBase._iccid.__func__)


class SimOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    phone: str
    iccid: str | None
    operator: str | None
    tariff: str | None
    status: str
    activated_on: date | None
    expires_on: date | None
    note: str | None
    archived_at: UtcDt | None
    device_id: uuid.UUID | None = None
    device_imei: str | None = None
