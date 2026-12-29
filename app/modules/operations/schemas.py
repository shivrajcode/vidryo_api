"""Pydantic request/response models for operations (owner: Anuj)."""

from datetime import date, datetime, time
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class BoardingStatusResponse(BaseModel):
    """Read-only boarding status for one student."""

    student_id: UUID
    trip_date: date
    direction: str
    boarded: bool
    recorded_at: datetime


class TransportStopResponse(BaseModel):
    """A stop on a student's assigned transport route."""

    stop_id: UUID | None
    stop_name: str | None
    scheduled_time: time | None


class BusLocationResponse(BaseModel):
    """Latest available location of a bus."""

    route_id: UUID
    latitude: float
    longitude: float
    speed_kmh: float | None
    recorded_at: datetime


class TransportRouteResponse(BaseModel):
    """Student's assigned transport route information."""

    route_id: UUID
    route_name: str
    vehicle_number: str | None
    stop: TransportStopResponse | None


class TransportStatusResponse(BaseModel):
    """Combined transport information."""

    student_id: UUID
    route: TransportRouteResponse
    boarding: BoardingStatusResponse | None
    bus_location: BusLocationResponse | None
    estimated_arrival_minutes: int | None = None
    eta_message: str | None = None


class LibraryBorrowRequestCreate(BaseModel):
    """A student's request to borrow a Library book."""

    book_id: UUID

class TransportGPSDeviceCreate(BaseModel):
    """Register a dedicated GPS tracker or driver phone."""

    device_type: Literal["gps_tracker", "driver_phone"]
    device_name: str = Field(min_length=1, max_length=120)
    route_id: UUID | None = None
    staff_member_id: UUID | None = None

    @model_validator(mode="after")
    def validate_device_owner(self):
        self.device_name = self.device_name.strip()

        if not self.device_name:
            raise ValueError("Device name cannot be empty")

        if self.device_type == "gps_tracker":
            if self.route_id is None or self.staff_member_id is not None:
                raise ValueError(
                    "A GPS tracker requires a route_id and no staff_member_id"
                )

        if self.device_type == "driver_phone":
            if self.route_id is not None:
                raise ValueError(
                    "A driver phone must not have a route_id"
                )

        return self

class TransportDriverAssignmentCreate(BaseModel):
    """Assign a registered driver phone to a bus route."""

    route_id: UUID
    staff_member_id: UUID
    device_id: UUID
    starts_at: datetime


class TransportDriverAssignmentClose(BaseModel):
    """Close an active driver assignment."""

    ends_at: datetime

class TransportGPSLocationCreate(BaseModel):
    """GPS coordinates submitted by a registered tracking device."""

    route_id: UUID
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    speed_kmh: float | None = Field(default=None, ge=0, le=200)
    recorded_at: datetime | None = None