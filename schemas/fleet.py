import re
import uuid
from datetime import date, datetime
from typing import Literal

from schemas.common import UtcDt
from schemas.events import Schedule
from pydantic import BaseModel, Field, field_validator

VIN_RE = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")


class Page(BaseModel):
    items: list
    total: int
    page: int
    page_size: int


class VehicleBase(BaseModel):
    plate_number: str = Field(min_length=3, max_length=20)
    name: str | None = Field(None, max_length=100)
    brand: str | None = Field(None, max_length=50)
    model: str | None = Field(None, max_length=50)
    year: int | None = Field(None, ge=1950, le=2100)
    vehicle_type: str | None = Field(None, max_length=50)
    vin: str | None = None
    odometer_km: float | None = Field(None, ge=0)
    fuel_type: Literal["petrol", "diesel", "methane", "propane", "electric", "hybrid"] | None = None
    tank_capacity_l: float | None = Field(None, gt=0, le=5000)
    status: Literal["active", "maintenance", "inactive"] = "active"
    note: str | None = Field(None, max_length=2000)

    @field_validator("plate_number")
    @classmethod
    def _plate(cls, v: str) -> str:
        return re.sub(r"\s+", "", v).upper()

    @field_validator("vin")
    @classmethod
    def _vin(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        v = v.strip().upper()
        if not VIN_RE.match(v):
            raise ValueError("VIN 17 ta belgi bo'lishi kerak (I, O, Q harflarisiz)")
        return v


class VehicleCreate(VehicleBase):
    pass


class VehicleUpdate(BaseModel):
    plate_number: str | None = Field(None, min_length=3, max_length=20)
    name: str | None = None
    brand: str | None = None
    model: str | None = None
    year: int | None = Field(None, ge=1950, le=2100)
    vehicle_type: str | None = None
    vin: str | None = None
    odometer_km: float | None = Field(None, ge=0)
    fuel_type: Literal["petrol", "diesel", "methane", "propane", "electric", "hybrid"] | None = None
    tank_capacity_l: float | None = Field(None, gt=0, le=5000)
    status: Literal["active", "maintenance", "inactive"] | None = None
    note: str | None = None

    _plate = field_validator("plate_number")(VehicleBase._plate.__func__)
    _vin = field_validator("vin")(VehicleBase._vin.__func__)


class VehicleOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    plate_number: str
    name: str | None
    brand: str | None
    model: str | None
    year: int | None
    vehicle_type: str | None
    vin: str | None
    odometer_km: float | None
    fuel_type: str | None = None
    tank_capacity_l: float | None = None
    status: str
    note: str | None
    archived_at: UtcDt | None
    driver_id: uuid.UUID | None = None
    driver_name: str | None = None


class DocumentIn(BaseModel):
    doc_type: Literal["passport", "insurance", "inspection", "other"]
    number: str | None = Field(None, max_length=60)
    issued_on: date | None = None
    expires_on: date | None = None
    note: str | None = Field(None, max_length=1000)

    @field_validator("expires_on")
    @classmethod
    def _order(cls, v, info):
        if v and info.data.get("issued_on") and v < info.data["issued_on"]:
            raise ValueError("Amal qilish muddati berilgan sanadan oldin bo'lishi mumkin emas")
        return v


class DocumentOut(DocumentIn):
    model_config = {"from_attributes": True}
    id: uuid.UUID


class MaintenanceIn(BaseModel):
    kind: Literal["service", "repair"]
    performed_on: date
    odometer_km: float | None = Field(None, ge=0)
    description: str = Field(min_length=1, max_length=2000)
    cost: float | None = Field(None, ge=0)


class MaintenanceOut(MaintenanceIn):
    model_config = {"from_attributes": True}
    id: uuid.UUID


class DriverBase(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    phone: str | None = Field(None, max_length=20)
    license_number: str | None = Field(None, max_length=50)
    license_expires_on: date | None = None
    status: Literal["active", "on_leave", "inactive"] = "active"
    note: str | None = Field(None, max_length=2000)
    shift: Schedule | None = None    # ish smenasi (kunlar va vaqt oralig'i, Asia/Tashkent)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if not v:
            return None
        digits = re.sub(r"[\s\-()]", "", v)
        if not re.fullmatch(r"\+?\d{9,15}", digits):
            raise ValueError("Telefon raqami noto'g'ri")
        return digits


class DriverCreate(DriverBase):
    pass


class DriverUpdate(BaseModel):
    first_name: str | None = Field(None, min_length=1, max_length=100)
    last_name: str | None = Field(None, min_length=1, max_length=100)
    phone: str | None = None
    license_number: str | None = None
    license_expires_on: date | None = None
    status: Literal["active", "on_leave", "inactive"] | None = None
    note: str | None = None
    shift: Schedule | None = None

    _phone = field_validator("phone")(DriverBase._phone.__func__)


class DriverOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    first_name: str
    last_name: str
    phone: str | None
    license_number: str | None
    license_expires_on: date | None
    status: str
    note: str | None
    shift: dict | None = None
    archived_at: UtcDt | None
    vehicle_id: uuid.UUID | None = None
    vehicle_plate: str | None = None


class AssignIn(BaseModel):
    vehicle_id: uuid.UUID


class AssignmentOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    driver_id: uuid.UUID
    vehicle_id: uuid.UUID
    valid_from: UtcDt
    valid_to: UtcDt | None
