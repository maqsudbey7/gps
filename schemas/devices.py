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
    if v and "sos_io" in v and (isinstance(v["sos_io"], bool) or not isinstance(v["sos_io"], int) or not 1 <= v["sos_io"] <= 65535):
        raise ValueError("config.sos_io: 1–65535 oralig'idagi IO raqami bo'lishi kerak")
    return v


class DeviceCreate(BaseModel):
    imei: str
    model: str | None = Field(None, max_length=100)
    manufacturer: str | None = Field(None, max_length=100)
    protocol: Protocol | None = None
    firmware: str | None = Field(None, max_length=50)
    config: dict = Field(default_factory=dict)

    _imei = field_validator("imei")(_imei)
    _config = field_validator("config")(_config)


class DeviceUpdate(BaseModel):
    model: str | None = Field(None, max_length=100)
    manufacturer: str | None = Field(None, max_length=100)
    protocol: Protocol | None = None
    firmware: str | None = Field(None, max_length=50)
    config: dict | None = None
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
    last_seen_at: UtcDt | None
    last_lat: float | None
    last_lon: float | None
    last_gps_time: UtcDt | None
    archived_at: UtcDt | None
    connection_status: str = "offline"  # online | stale | offline (hisoblanadi)
    vehicle_plate: str | None = None


class AttachIn(BaseModel):
    vehicle_id: uuid.UUID


class DeviceAssignmentOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    device_id: uuid.UUID
    vehicle_id: uuid.UUID
    valid_from: UtcDt
    valid_to: UtcDt | None
