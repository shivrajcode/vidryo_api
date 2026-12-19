"""Business logic for operations (owner: Anuj).

Rules:
- Always filter queries by user.school_id.
- Numbers (totals, averages, counts) are computed here in code, never by AI.
- Every AI call must be logged to the ai_requests table.
"""

"""Business logic for operations (owner: Anuj).

Rules:
- Always filter queries by user.school_id.
- Numbers (totals, averages, counts) are computed here in code, never by AI.
- Every AI call must be logged to the ai_requests table.
"""

from datetime import date
from uuid import UUID

from fastapi import HTTPException, status

from app.core.auth import User
from app.core.supabase import get_supabase
from app.modules.operations.schemas import (
    BoardingStatusResponse,
    BusLocationResponse,
    TransportRouteResponse,
    TransportStopResponse,
    TransportStatusResponse,
)


async def get_accessible_student_ids(user: User) -> list[UUID]:
    """Return student IDs this user is permitted to access."""

    sb = get_supabase()

    if user.school_id is None:
        if user.role == "super_admin":
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Super admin must select a school and student context",
            )

        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Your account is not assigned to a school",
        )

    school_id = str(user.school_id)

    if user.role == "student":
        result = await (
            sb.table("students")
            .select("id")
            .eq("profile_id", str(user.id))
            .eq("school_id", school_id)
            .eq("is_active", True)
            .execute()
        )

    elif user.role == "parent":
        result = await (
            sb.table("parent_students")
            .select("student_id")
            .eq("parent_profile_id", str(user.id))
            .eq("school_id", school_id)
            .execute()
        )

    elif user.role in {"teacher", "school_admin"}:
        result = await (
            sb.table("students")
            .select("id")
            .eq("school_id", school_id)
            .eq("is_active", True)
            .execute()
        )

    elif user.role == "super_admin":
        result = await (
            sb.table("students")
            .select("id")
            .eq("school_id", school_id)
            .eq("is_active", True)
            .execute()
        )

    else:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Your role cannot access student transport records",
        )

    rows = result.data or []

    student_ids = []

    for row in rows:
        student_id = row.get("student_id") or row.get("id")

        if student_id:
            student_ids.append(UUID(str(student_id)))

    return list(dict.fromkeys(student_ids))


async def get_transport_status(
    user: User,
    student_id: UUID,
    trip_date: date | None = None,
    direction: str = "pickup",
) -> TransportStatusResponse:
    """Get read-only transport information for an accessible student."""

    if direction not in {"pickup", "dropoff"}:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Direction must be pickup or dropoff",
        )

    if user.school_id is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "School context is required",
        )

    school_id = str(user.school_id)
    student_id_text = str(student_id)
    sb = get_supabase()

    accessible_ids = await get_accessible_student_ids(user)

    if student_id not in accessible_ids:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You cannot access this student's transport information",
        )

    # 1. Find the student's assigned route.
    assignment_result = await (
        sb.table("student_transport")
        .select("route_id, stop_id")
        .eq("student_id", student_id_text)
        .eq("school_id", school_id)
        .limit(2)
        .execute()
    )

    assignments = assignment_result.data or []

    if len(assignments) != 1:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Student transport assignment not found or ambiguous",
        )

    assignment = assignments[0]
    route_id = assignment["route_id"]
    stop_id = assignment.get("stop_id")

    # 2. Find the route within the same school.
    route_result = await (
        sb.table("transport_routes")
        .select("id, name, vehicle_number, is_active")
        .eq("id", route_id)
        .eq("school_id", school_id)
        .limit(1)
        .execute()
    )

    routes = route_result.data or []

    if not routes or not routes[0]["is_active"]:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Active transport route not found",
        )

    route = routes[0]

    # 3. Get the assigned stop, if one exists.
    stop_response = None

    if stop_id:
        stop_result = await (
            sb.table("route_stops")
            .select("id, name, scheduled_time")
            .eq("id", stop_id)
            .eq("route_id", route_id)
            .eq("school_id", school_id)
            .limit(1)
            .execute()
        )

        stops = stop_result.data or []

        if stops:
            stop = stops[0]

            stop_response = TransportStopResponse(
                stop_id=UUID(str(stop["id"])),
                stop_name=stop["name"],
                scheduled_time=stop.get("scheduled_time"),
            )

    # 4. Get the latest boarding event for the requested trip.
    boarding_response = None
    requested_date = trip_date or date.today()

    boarding_result = await (
        sb.table("boarding_events")
        .select(
            "student_id, trip_date, direction, boarded, recorded_at"
        )
        .eq("student_id", student_id_text)
        .eq("route_id", route_id)
        .eq("school_id", school_id)
        .eq("trip_date", requested_date.isoformat())
        .eq("direction", direction)
        .order("recorded_at", desc=True)
        .limit(1)
        .execute()
    )

    boarding_rows = boarding_result.data or []

    if boarding_rows:
        boarding = boarding_rows[0]

        boarding_response = BoardingStatusResponse(
            student_id=UUID(str(boarding["student_id"])),
            trip_date=boarding["trip_date"],
            direction=boarding["direction"],
            boarded=boarding["boarded"],
            recorded_at=boarding["recorded_at"],
        )

    # 5. Get the latest bus location for this route.
    location_result = await (
        sb.table("bus_locations")
        .select("route_id, lat, lng, speed_kmh, recorded_at")
        .eq("route_id", route_id)
        .eq("school_id", school_id)
        .order("recorded_at", desc=True)
        .limit(1)
        .execute()
    )

    location_rows = location_result.data or []
    location_response = None

    if location_rows:
        location = location_rows[0]

        location_response = BusLocationResponse(
            route_id=UUID(str(location["route_id"])),
            latitude=location["lat"],
            longitude=location["lng"],
            speed_kmh=location.get("speed_kmh"),
            recorded_at=location["recorded_at"],
        )

    return TransportStatusResponse(
        student_id=student_id,
        route=TransportRouteResponse(
            route_id=UUID(str(route["id"])),
            route_name=route["name"],
            vehicle_number=route.get("vehicle_number"),
            stop=stop_response,
        ),
        boarding=boarding_response,
        bus_location=location_response,
        estimated_arrival_minutes=None,
        eta_message="ETA is not available yet. Road-distance calculation has not been implemented.",
    )
