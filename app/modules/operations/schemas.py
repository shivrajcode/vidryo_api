"""Pydantic request/response models for operations (owner: Anuj)."""


"""Pydantic request/response models for operations (owner: Anuj)."""

from datetime import date, datetime, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict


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
