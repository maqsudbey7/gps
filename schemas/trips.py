import uuid
from datetime import date, datetime

from schemas.common import UtcDt
from pydantic import BaseModel


class TripOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    vehicle_id: uuid.UUID
    driver_id: uuid.UUID | None
    day: date
    started_at: UtcDt
    ended_at: UtcDt
    start_lat: float
    start_lon: float
    end_lat: float
    end_lon: float
    distance_km: float
    duration_s: int
    moving_s: int
    max_speed_kmh: float | None
    avg_speed_kmh: float | None
    stops_count: int
    in_progress: bool
    incomplete: bool
    vehicle_plate: str | None = None
    driver_name: str | None = None


class StopOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    arrived_at: UtcDt
    departed_at: UtcDt | None
    duration_s: int
    lat: float
    lon: float
    ignition_on: bool | None
