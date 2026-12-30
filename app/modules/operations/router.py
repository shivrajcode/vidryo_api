"""Transport, reception, library and canteen assistants.
Read-only, limited by role and staff department.
Owner: Anuj
"""

import hashlib
import logging
import secrets
from datetime import date, datetime, time, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.core.auth import CurrentUser, User
from app.core.supabase import get_supabase
from app.modules.operations.library import (
    create_library_borrow_request,
    get_library_loans,
    get_pending_library_borrow_requests,
    search_books,
)
from app.modules.operations.permissions import (
    require_assistant_access,
    require_transport_management_access,
)
from app.modules.operations.school_context import SchoolContext
from app.modules.operations.schemas import (
    LibraryBorrowRequestCreate,
    TransportDriverAssignmentClose,
    TransportDriverAssignmentCreate,
    TransportGPSDeviceCreate,
    TransportGPSLocationCreate,
)

logger = logging.getLogger(__name__)

router = APIRouter()

gps_device_bearer = HTTPBearer(auto_error=False)

async def get_authenticated_gps_device(
    credentials: HTTPAuthorizationCredentials | None = Depends(gps_device_bearer),
) -> dict:
    """Authenticate a registered GPS device using its bearer token."""

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing GPS device bearer token",
        )

    token_hash = hashlib.sha256(
        credentials.credentials.encode("utf-8")
    ).hexdigest()

    sb = get_supabase()

    try:
        result = await (
            sb.table("bus_tracking_devices")
            .select(
                "id, school_id, device_type, route_id, "
                "staff_member_id, is_active"
            )
            .eq("token_hash", token_hash)
            .eq("is_active", True)
            .limit(2)
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to verify GPS device",
        )

    devices = result.data or []

    if len(devices) != 1:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive GPS device token",
        )

    return devices[0]

def check_assistant_access(assistant: str):
    """Create an asynchronous permission dependency."""

    async def checker(user: CurrentUser) -> User:
        await require_assistant_access(user, assistant)
        return user

    return checker


@router.get("/")
async def module_info(user: CurrentUser) -> dict:
    return {
        "module": "operations",
        "owner": "Anuj",
        "you": user.role,
        "assistants": [
            "transport",
            "reception",
            "library",
            "canteen",
        ],
        "access": "role-restricted, read-only",
    }


@router.get("/available-assistants")
async def get_available_assistants(user: CurrentUser) -> dict:
    """Return only Operations Assistants accessible to the current user."""

    assistant_ids = (
        "transport",
        "reception",
        "library",
        "canteen",
    )

    available = []

    for assistant in assistant_ids:
        try:
            await require_assistant_access(user, assistant)
            available.append(assistant)

        except HTTPException as exc:
            if exc.status_code == status.HTTP_403_FORBIDDEN:
                continue

            raise

    return {"assistants": available}


@router.get("/transport")
async def transport_access(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    return {
        "assistant": "transport",
        "access": "granted",
        "role": user.role,
        "school_id": str(school_id),
        "read_only": True,
    }


@router.get("/reception")
async def reception_access(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("reception")),
) -> dict:
    return {
        "assistant": "reception",
        "access": "granted",
        "role": user.role,
        "school_id": str(school_id),
        "read_only": True,
    }


@router.get("/library")
async def library_access(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("library")),
) -> dict:
    return {
        "assistant": "library",
        "access": "granted",
        "role": user.role,
        "school_id": str(school_id),
        "read_only": True,
    }


@router.get("/library/books")
async def search_library_books(
    school_id: SchoolContext,
    q: str | None = None,
    category: str | None = None,
    page: int = 1,
    page_size: int = 20,
    user: User = Depends(check_assistant_access("library")),
) -> list[dict]:
    """Search books in the selected school's Library."""

    return await search_books(
        school_id=school_id,
        query=q,
        category=category,
        page=page,
        page_size=page_size,
    )

@router.get("/library/my-loans")
async def my_library_loans(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("library")),
) -> list[dict]:
    """Return the authenticated parent's or student's own Library loans."""

    if user.role not in {"parent", "student"}:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This endpoint is only for parents and students",
        )

    return await get_library_loans(
        school_id=school_id,
        user=user,
    )


@router.get("/library/loans")
async def school_library_loans(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("library")),
) -> list[dict]:
    """Return school-wide Library loans to authorized administrators and staff."""

    if user.role not in {"school_admin", "super_admin", "staff"}:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You cannot view school-wide Library loans",
        )

    return await get_library_loans(
        school_id=school_id,
        user=user,
    )


@router.get("/library/borrow-requests")
async def list_pending_library_borrow_requests(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("library")),
) -> list[dict]:
    """List pending borrowing requests for authorized Library managers."""

    if user.role not in {"staff", "school_admin", "super_admin"}:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You cannot view Library borrowing requests",
        )

    return await get_pending_library_borrow_requests(
        school_id=school_id,
    )


@router.post("/library/borrow-requests", status_code=status.HTTP_201_CREATED)
async def submit_library_borrow_request(
    payload: LibraryBorrowRequestCreate,
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("library")),
) -> dict:
    """Submit a borrowing request for the authenticated student."""

    return await create_library_borrow_request(
        school_id=school_id,
        user=user,
        book_id=payload.book_id,
    )


@router.get("/canteen")
async def canteen_access(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("canteen")),
) -> dict:
    return {
        "assistant": "canteen",
        "access": "granted",
        "role": user.role,
        "school_id": str(school_id),
        "read_only": True,
    }


@router.get("/transport/routes")
async def list_transport_routes(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> list[dict]:
    """List active routes belonging to the selected school."""

    # Full route directory is restricted to administrators
    # and staff whose department is Transport.
    if user.role not in {"super_admin", "school_admin", "staff"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view the full transport route directory",
        )

    sb = get_supabase()

    try:
        result = await (
            sb.table("transport_routes")
            .select(
                "id, name, vehicle_number, driver_name, is_active"
            )
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .order("name")
            .execute()
        )

    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve transport routes",
        )

    return result.data or []


@router.get("/transport/routes/{route_id}/latest-location")
async def get_latest_transport_gps_location(
    route_id: UUID,
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    """Return the latest GPS location for a route in the selected school."""

    if user.role not in {"super_admin", "school_admin", "staff"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view live transport locations",
        )

    sb = get_supabase()

    # First verify that the route belongs to the selected school.
    try:
        route_result = await (
            sb.table("transport_routes")
            .select("id")
            .eq("id", str(route_id))
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .limit(1)
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to verify transport route",
        )

    if not route_result.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transport route not found",
        )

    # Retrieve only the newest GPS location for this school and route.
    try:
        location_result = await (
            sb.table("bus_locations")
            .select(
                "id, school_id, device_id, route_id, "
                "lat, lng, speed_kmh, recorded_at"
            )
            .eq("school_id", str(school_id))
            .eq("route_id", str(route_id))
            .order("recorded_at", desc=True)
            .order("id", desc=True)
            .limit(1)
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve latest GPS location",
        )

    locations = location_result.data or []

    return {
        "location": locations[0] if locations else None
    }

@router.get("/transport/routes/{route_id}/devices")
async def list_transport_gps_devices(
    route_id: UUID,
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    """List registered GPS devices for a route in the selected school."""

    if user.role not in {"super_admin", "school_admin", "staff"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view transport GPS devices",
        )

    sb = get_supabase()

    try:
        result = await (
            sb.table("bus_tracking_devices")
            .select(
                "id, device_type, device_name, route_id, "
                "staff_member_id, is_active, last_seen_at, created_at"
            )
            .eq("school_id", str(school_id))
            .eq("route_id", str(route_id))
            .eq("device_type", "gps_tracker")
            .eq("is_active", True)
            .order("created_at", desc=True)
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve GPS devices",
        )

    return {"devices": result.data or []}

@router.get("/transport/gps/driver-phones")
async def list_transport_driver_phones(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    """List active registered driver phones in the selected school."""

    await require_transport_management_access(user, school_id)

    sb = get_supabase()

    try:
        result = await (
            sb.table("bus_tracking_devices")
            .select(
                "id, school_id, device_type, device_name, "
                "route_id, staff_member_id, is_active, "
                "last_seen_at, created_at"
            )
            .eq("school_id", str(school_id))
            .eq("device_type", "driver_phone")
            .eq("is_active", True)
            .order("created_at", desc=True)
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve registered driver phones",
        )

    return {"devices": result.data or []}

@router.get("/transport/staff")
async def list_transport_staff(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    """List active Transport staff in the selected school."""

    await require_transport_management_access(user, school_id)

    sb = get_supabase()

    try:
        result = await (
            sb.table("staff_members")
            .select("id, full_name, designation, department")
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .order("full_name")
            .execute()
        )

        transport_staff = [
            staff
            for staff in (result.data or [])
            if (staff.get("department") or "").strip().casefold()
            == "transport"
        ]

        return {"staff": transport_staff}

    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve Transport staff",
        )

@router.get("/transport/routes/{route_id}/stops")
async def list_route_stops(
    route_id: UUID,
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> list[dict]:
    """List stops for a route belonging to the selected school."""

    if user.role not in {"super_admin", "school_admin", "staff"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view the full route stop directory",
        )

    sb = get_supabase()

    try:
        # First verify that the route belongs to this school.
        route_result = await (
            sb.table("transport_routes")
            .select("id")
            .eq("id", str(route_id))
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .limit(1)
            .execute()
        )

        if not route_result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Route not found in the selected school",
            )

        # Then retrieve the route's stops.
        result = await (
            sb.table("route_stops")
            .select("id, route_id, name, sequence, lat, lng, scheduled_time")
            .eq("school_id", str(school_id))
            .eq("route_id", str(route_id))
            .order("sequence")
            .execute()
        )

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve route stops",
        )

    return result.data or []



@router.get("/transport/routes/{route_id}/students")
async def list_route_students(
    route_id: UUID,
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> list[dict]:
    """List students assigned to a route within the selected school."""

    if user.role not in {"super_admin", "school_admin", "staff"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view the full student transport directory",
        )

    sb = get_supabase()

    try:
        route_result = await (
            sb.table("transport_routes")
            .select("id")
            .eq("id", str(route_id))
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .limit(1)
            .execute()
        )

        if not route_result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Route not found in the selected school",
            )

        assignment_result = await (
            sb.table("student_transport")
            .select(
                "student_id, stop_id, students!inner(id, student_code, full_name, is_active)"
            )
            .eq("school_id", str(school_id))
            .eq("route_id", str(route_id))
            .eq("students.school_id", str(school_id))
            .eq("students.is_active", True)
            .execute()
        )

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve route students",
        )

    return assignment_result.data or []



@router.get("/transport/routes/{route_id}/boarding")
async def list_route_boarding_events(
    route_id: UUID,
    trip_date: date,
    direction: Literal["to_school", "to_home"],
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> list[dict]:
    """Retrieve recorded boarding events for a route."""

    if user.role not in {"super_admin", "school_admin", "staff"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view the full boarding directory",
        )

    sb = get_supabase()

    try:
        route_result = await (
            sb.table("transport_routes")
            .select("id")
            .eq("id", str(route_id))
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .limit(1)
            .execute()
        )

        if not route_result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Route not found in the selected school",
            )

        result = await (
            sb.table("boarding_events")
            .select(
                "id, student_id, route_id, stop_id, trip_date, "
                "direction, boarded, recorded_at"
            )
            .eq("school_id", str(school_id))
            .eq("route_id", str(route_id))
            .eq("trip_date", trip_date.isoformat())
            .eq("direction", direction)
            .order("recorded_at", desc=True)
            .execute()
        )

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve boarding events",
        )

    return result.data or []



@router.get("/transport/routes/{route_id}/boarding-status")
async def get_route_boarding_status(
    route_id: UUID,
    trip_date: date,
    direction: Literal["to_school", "to_home"],
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> list[dict]:
    """Compare assigned students with their recorded boarding events."""

    if user.role not in {"super_admin", "school_admin", "staff"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view the full boarding directory",
        )

    sb = get_supabase()

    try:
        # Verify that this route belongs to the selected active school.
        route_result = await (
            sb.table("transport_routes")
            .select("id")
            .eq("id", str(route_id))
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .limit(1)
            .execute()
        )

        if not route_result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Route not found in the selected school",
            )

        # Retrieve active students assigned to this route.
        roster_result = await (
            sb.table("student_transport")
            .select(
                "student_id, stop_id, "
                "students!inner(id, student_code, full_name, is_active)"
            )
            .eq("school_id", str(school_id))
            .eq("route_id", str(route_id))
            .eq("students.school_id", str(school_id))
            .eq("students.is_active", True)
            .execute()
        )

        # Retrieve recorded boarding events for this trip.
        events_result = await (
            sb.table("boarding_events")
            .select(
                "student_id, boarded, recorded_at, stop_id"
            )
            .eq("school_id", str(school_id))
            .eq("route_id", str(route_id))
            .eq("trip_date", trip_date.isoformat())
            .eq("direction", direction)
            .execute()
        )

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve boarding status",
        )

    # Index recorded events by student ID.
    events_by_student = {
        event["student_id"]: event
        for event in (events_result.data or [])
    }

    # Compare the assigned roster against recorded events.
    response = []

    for assignment in (roster_result.data or []):
        student = assignment["students"]
        student_id = assignment["student_id"]
        event = events_by_student.get(student_id)

        if event is None:
            boarding_status = "not_recorded"
            recorded_at = None
        elif event["boarded"]:
            boarding_status = "boarded"
            recorded_at = event["recorded_at"]
        else:
            boarding_status = "missed"
            recorded_at = event["recorded_at"]

        response.append({
            "student_id": student_id,
            "student_code": student["student_code"],
            "student_name": student["full_name"],
            "stop_id": assignment["stop_id"],
            "boarding_status": boarding_status,
            "recorded_at": recorded_at,
        })

    return response



@router.get("/transport/routes/{route_id}/boarding-evaluation")
async def evaluate_route_boarding(
    route_id: UUID,
    trip_date: date,
    direction: Literal["to_school"],
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> list[dict]:
    """Evaluate boarding status against each stop's pickup deadline."""

    if user.role not in {"super_admin", "school_admin", "staff"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view the full boarding directory",
        )

    sb = get_supabase()
    school_tz = ZoneInfo("Asia/Kathmandu")
    now_local = datetime.now(school_tz)
    grace_minutes = 10

    try:
        # Verify the route belongs to the selected school.
        route_result = await (
            sb.table("transport_routes")
            .select("id")
            .eq("id", str(route_id))
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .limit(1)
            .execute()
        )

        if not route_result.data:
            raise HTTPException(
                status_code=404,
                detail="Route not found in the selected school",
            )

        # Get active students assigned to this route.
        roster_result = await (
            sb.table("student_transport")
            .select(
                "student_id, stop_id, "
                "students!inner(id, student_code, full_name, is_active)"
            )
            .eq("school_id", str(school_id))
            .eq("route_id", str(route_id))
            .eq("students.school_id", str(school_id))
            .eq("students.is_active", True)
            .execute()
        )

        roster = roster_result.data or []

        # Retrieve attendance records for the assigned students.
        student_ids = [
            row["student_id"]
        for row in roster
        ]

        attendance_by_student = {}

        if student_ids:
            attendance_result = await (
                sb.table("attendance_records")
                .select("student_id, status")
                .eq("school_id", str(school_id))
                .eq("date", trip_date.isoformat())
                .in_("student_id", student_ids)
                .execute()
            )

            attendance_by_student = {
                row["student_id"]: row["status"]
                for row in (attendance_result.data or [])
            }

        # Retrieve schedules for the assigned stops.
        stop_ids = list({
            row["stop_id"]
            for row in roster
            if row.get("stop_id")
        })

        stops_by_id = {}

        if stop_ids:
            stops_result = await (
                sb.table("route_stops")
                .select("id, name, scheduled_time")
                .eq("school_id", str(school_id))
                .eq("route_id", str(route_id))
                .in_("id", stop_ids)
                .execute()
            )

            stops_by_id = {
                stop["id"]: stop
                for stop in (stops_result.data or [])
            }

        # Only successful boarding scans count as boarded.
        events_result = await (
            sb.table("boarding_events")
            .select("student_id, recorded_at")
            .eq("school_id", str(school_id))
            .eq("route_id", str(route_id))
            .eq("trip_date", trip_date.isoformat())
            .eq("direction", direction)
            .eq("boarded", True)
            .execute()
        )

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to evaluate boarding status",
        )

    events_by_student = {
        event["student_id"]: event
        for event in (events_result.data or [])
    }

    response = []

    for assignment in roster:
        student = assignment["students"]
        student_id = assignment["student_id"]
        stop_id = assignment["stop_id"]

        event = events_by_student.get(student_id)
        stop = stops_by_id.get(stop_id) if stop_id else None

        scheduled_time = stop.get("scheduled_time") if stop else None

        deadline = None
        deadline_iso = None

        if scheduled_time:
            pickup_time = time.fromisoformat(str(scheduled_time))
            scheduled_datetime = datetime.combine(
                trip_date,
                pickup_time,
                tzinfo=school_tz,
            )

            deadline = scheduled_datetime + timedelta(minutes=grace_minutes)

            deadline_iso = deadline.isoformat()

        attendance_status = attendance_by_student.get(student_id)

        if event:
            boarding_status = "boarded"
            recorded_at = event["recorded_at"]

        elif attendance_status in {"absent", "excused"}:
            boarding_status = "not_expected"
            recorded_at = None

        elif attendance_status not in {"present", "late"}:
            boarding_status = "attendance_not_recorded"
            recorded_at = None

        elif deadline is None:
            boarding_status = "schedule_missing"
            recorded_at = None

        elif now_local >= deadline:
            boarding_status = "missed_candidate"
            recorded_at = None

        else:
            boarding_status = "awaiting_boarding"
            recorded_at = None


        response.append({
            "student_id": student_id,
            "student_code": student["student_code"],
            "student_name": student["full_name"],
            "attendance_status": attendance_status,
            "stop_id": stop_id,
            "stop_name": stop["name"] if stop else None,
            "scheduled_time": str(scheduled_time) if scheduled_time else None,
            "deadline": deadline_iso,
            "boarding_status": boarding_status,
            "recorded_at": recorded_at,
        })

    return response


async def _get_student_transport_details(sb, school_id, student):
    """Retrieve transport details for one verified student."""

    assignment_result = await (
        sb.table("student_transport")
        .select("route_id, stop_id")
        .eq("school_id", str(school_id))
        .eq("student_id", str(student["id"]))
        .limit(1)
        .execute()
    )

    assignments = assignment_result.data or []

    if not assignments:
        return {
            "student_id": student["id"],
            "student_code": student["student_code"],
            "student_name": student["full_name"],
            "transport": None,
        }

    assignment = assignments[0]

    route_result = await (
        sb.table("transport_routes")
        .select("id, name, vehicle_number, driver_name")
        .eq("id", str(assignment["route_id"]))
        .eq("school_id", str(school_id))
        .eq("is_active", True)
        .limit(1)
        .execute()
    )

    routes = route_result.data or []

    if not routes:
        return {
            "student_id": student["id"],
            "student_code": student["student_code"],
            "student_name": student["full_name"],
            "transport": None,
        }

    route = routes[0]
    stop = None

    if assignment.get("stop_id"):
        stop_result = await (
            sb.table("route_stops")
            .select("id, name, sequence, scheduled_time")
            .eq("id", str(assignment["stop_id"]))
            .eq("route_id", str(route["id"]))
            .eq("school_id", str(school_id))
            .limit(1)
            .execute()
        )

        stops = stop_result.data or []
        stop = stops[0] if stops else None

    return {
        "student_id": student["id"],
        "student_code": student["student_code"],
        "student_name": student["full_name"],
        "transport": {
            "route_id": route["id"],
            "route_name": route["name"],
            "vehicle_number": route["vehicle_number"],
            "driver_name": route["driver_name"],
            "stop": stop,
        },
    }


@router.get("/transport/my-transport")
async def get_my_transport(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    """Return transport information for the authenticated student."""

    if user.role != "student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This endpoint is only for student accounts",
        )

    sb = get_supabase()

    try:
        student_result = await (
            sb.table("students")
            .select("id, student_code, full_name")
            .eq("profile_id", str(user.id))
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .limit(1)
            .execute()
        )

        students = student_result.data or []

        if not students:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No active student record is linked to this account",
            )

        result = await _get_student_transport_details(
            sb, school_id, students[0]
        )

        return result

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve your transport information",
        )


@router.get("/transport/my-child")
async def get_my_children_transport(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> list[dict]:
    """Return transport information for the authenticated parent's children."""

    if user.role != "parent":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This endpoint is only for parent accounts",
        )

    sb = get_supabase()

    try:
        relationship_result = await (
            sb.table("parent_students")
            .select("student_id, relation")
            .eq("parent_profile_id", str(user.id))
            .eq("school_id", str(school_id))
            .execute()
        )

        relationships = relationship_result.data or []

        if not relationships:
            return []

        response = []

        for relationship in relationships:
            student_result = await (
                sb.table("students")
                .select("id, student_code, full_name")
                .eq("id", str(relationship["student_id"]))
                .eq("school_id", str(school_id))
                .eq("is_active", True)
                .limit(1)
                .execute()
            )

            students = student_result.data or []

            if not students:
                continue

            student_transport = await _get_student_transport_details(
                sb, school_id, students[0]
            )

            student_transport["relation"] = relationship["relation"]

            response.append(student_transport)

        return response

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve your children's transport information",
        )




@router.get("/reception/my-child")
async def get_my_child_pickup_events(
    user: CurrentUser,
    school_id: SchoolContext,
):
    """Return pickup events for the authenticated parent's linked children."""

    if user.role != "parent":
        raise HTTPException(
            status_code=403,
            detail="Only parents can access this endpoint",
        )

    sb = get_supabase()

    try:
        # Find only children linked to this parent in this school.
        links_result = await (
            sb.table("parent_students")
            .select("student_id")
            .eq("parent_profile_id", str(user.id))
            .eq("school_id", str(school_id))
            .execute()
        )

        links = links_result.data or []
        student_ids = list({
            link["student_id"]
            for link in links
            if link.get("student_id")
        })

        if not student_ids:
            return {
                "assistant": "reception",
                "events": [],
                "count": 0,
            }

        # Retrieve pickup events only for those linked children.
        events_result = await (
            sb.table("pickup_events")
            .select(
                "id, student_id, picked_by_name, picked_by_phone, "
                "authorized_pickup_id, is_authorized, is_unusual, "
                "flag_reason, picked_at"
            )
            .eq("school_id", str(school_id))
            .in_("student_id", student_ids)
            .order("picked_at", desc=True)
            .execute()
        )

        events = events_result.data or []

        return {
            "assistant": "reception",
            "events": events,
            "count": len(events),
        }

    except Exception:
        logger.exception("Unable to retrieve parent pickup events")
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve pickup information",
        )


@router.get("/reception/my-child/authorized-pickups")
async def get_my_child_authorized_pickups(
    user: CurrentUser,
    school_id: SchoolContext,
):
    """Return active authorized pickup people for the parent's linked children."""

    if user.role != "parent":
        raise HTTPException(
            status_code=403,
            detail="Only parents can access this endpoint",
        )

    sb = get_supabase()

    try:
        # Find the parent's linked children.
        links_result = await (
            sb.table("parent_students")
            .select("student_id")
            .eq("parent_profile_id", str(user.id))
            .eq("school_id", str(school_id))
            .execute()
        )

        links = links_result.data or []

        student_ids = list({
            link["student_id"]
            for link in links
            if link.get("student_id")
        })

        if not student_ids:
            return {
                "assistant": "reception",
                "authorized_pickups": [],
                "count": 0,
            }

        # Retrieve active authorized pickup people for linked children only.
        pickups_result = await (
            sb.table("authorized_pickups")
            .select(
                "id, student_id, person_name, relation, phone, is_active"
            )
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .in_("student_id", student_ids)
            .order("person_name")
            .execute()
        )

        pickups = pickups_result.data or []

        return {
            "assistant": "reception",
            "authorized_pickups": pickups,
            "count": len(pickups),
        }

    except Exception:
        logger.exception("Unable to retrieve authorized pickup information")
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve authorized pickup information",
        )


@router.get("/reception/pickup-events")
async def get_reception_pickup_events(
    user: CurrentUser,
    school_id: SchoolContext,
):
    """Return school-scoped pickup events with student release status."""

    if user.role not in {"staff", "school_admin", "super_admin"}:
        raise HTTPException(
            status_code=403,
            detail="Your role cannot view the Reception pickup dashboard",
        )

    if user.role == "staff":
        await require_assistant_access(user, "reception")

    sb = get_supabase()

    try:
        # 1. Retrieve the latest pickup attempts.
        events_result = await (
            sb.table("pickup_events")
            .select(
                "id, student_id, picked_by_name, picked_by_phone, "
                "is_authorized, is_unusual, flag_reason, picked_at, "
                "recorded_by"
            )
            .eq("school_id", str(school_id))
            .order("picked_at", desc=True)
            .limit(100)
            .execute()
        )

        events = events_result.data or []

        if not events:
            return {
                "assistant": "reception",
                "events": [],
                "count": 0,
            }

        # 2. Collect student and pickup event IDs.
        student_ids = list({
            event["student_id"]
            for event in events
            if event.get("student_id")
        })

        event_ids = list({
            event["id"]
            for event in events
            if event.get("id")
        })

        # 3. Retrieve student release records for these attempts.
        releases_result = await (
            sb.table("pickup_releases")
            .select(
                "pickup_event_id, released_at, released_by"
            )
            .eq("school_id", str(school_id))
            .in_("pickup_event_id", event_ids)
            .execute()
        ) if event_ids else None

        releases = (
            releases_result.data or []
        ) if releases_result else []

        releases_by_event = {
            release["pickup_event_id"]: release
            for release in releases
        }

        # 4. Collect pickup recorder and release staff IDs.
        recorder_ids = {
            event["recorded_by"]
            for event in events
            if event.get("recorded_by")
        }

        release_staff_ids = {
            release["released_by"]
            for release in releases
            if release.get("released_by")
        }

        profile_ids = list(recorder_ids | release_staff_ids)

        # 5. Retrieve student names and codes.
        students_result = await (
            sb.table("students")
            .select("id, full_name, student_code")
            .eq("school_id", str(school_id))
            .in_("id", student_ids)
            .execute()
        ) if student_ids else None

        # 6. Retrieve names of recording and releasing staff.
        profiles_result = await (
            sb.table("profiles")
            .select("id, full_name")
            .in_("id", profile_ids)
            .execute()
        ) if profile_ids else None

        students = {
            row["id"]: row
            for row in (students_result.data or [])
        } if students_result else {}

        profiles = {
            row["id"]: row
            for row in (profiles_result.data or [])
        } if profiles_result else {}

        # 7. Combine pickup attempts with their release status.
        response_events = []

        for event in events:
            student = students.get(event["student_id"], {})
            recorder = profiles.get(event.get("recorded_by"), {})
            release = releases_by_event.get(event["id"])

            release_staff = (
                profiles.get(release.get("released_by"), {})
                if release
                else {}
            )

            response_events.append({
                **event,
                "student_name": student.get("full_name"),
                "student_code": student.get("student_code"),
                "recorded_by_name": recorder.get("full_name"),
                "release_status": (
                    "released" if release else "not_released"
                ),
                "released_at": (
                    release.get("released_at") if release else None
                ),
                "released_by_name": (
                    release_staff.get("full_name") if release else None
                ),
            })

        return {
            "assistant": "reception",
            "events": response_events,
            "count": len(response_events),
        }

    except Exception:
        logger.exception("Unable to retrieve Reception pickup events")
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve Reception pickup events",
        )


class PickupEventCreate(BaseModel):
    student_id: UUID
    idempotency_key: UUID
    picked_by_name: str = Field(min_length=1, max_length=200)
    picked_by_phone: str | None = Field(default=None, max_length=30)

class PickupReleaseCreate(BaseModel):
    pickup_event_id: UUID
    idempotency_key: UUID
    verification_method: str = "in_person_identity_check"
    verification_notes: str | None = Field(
        default=None,
        max_length=500,
    )

@router.post("/reception/pickup-events")
async def create_reception_pickup_event(
    request: PickupEventCreate,
    user: CurrentUser,
    school_id: SchoolContext,
):
    """Record a pickup attempt and flag unauthorized pickups."""

    if user.role not in {"staff", "school_admin", "super_admin"}:
        raise HTTPException(
            status_code=403,
            detail="Your role cannot record pickup events",
        )

    if user.role == "staff":
        await require_assistant_access(user, "reception")

    sb = get_supabase()

    def same_pickup_request(existing: dict) -> bool:
        """Check whether an idempotency key represents the same pickup."""
        existing_name = (
            str(existing.get("picked_by_name") or "").strip().casefold()
        )
        submitted_name = request.picked_by_name.strip().casefold()

        existing_phone = (
            str(existing.get("picked_by_phone") or "").strip() or None
        )
        submitted_phone = (
            request.picked_by_phone.strip()
            if request.picked_by_phone
            else None
        )

        return (
            str(existing.get("student_id")) == str(request.student_id)
            and existing_name == submitted_name
            and existing_phone == submitted_phone
        )

    try:
        # 1. Verify the student belongs to the selected school.
        student_result = await (
            sb.table("students")
            .select("id")
            .eq("id", str(request.student_id))
            .eq("school_id", str(school_id))
            .limit(1)
            .execute()
        )

        if not student_result.data:
            raise HTTPException(
                status_code=404,
                detail="Student not found in the selected school",
            )


        # 2. Check whether this submission was already recorded.
        existing_result = await (
            sb.table("pickup_events")
            .select("*")
            .eq("school_id", str(school_id))
            .eq("idempotency_key", str(request.idempotency_key))
            .limit(1)
            .execute()
        )

        if existing_result.data:
            existing = existing_result.data[0]

            if not same_pickup_request(existing):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "This idempotency key was already used "
                        "for a different pickup request"
                    ),
                )

            return {
                "assistant": "reception",
                "message": "Pickup attempt was already recorded",
                "event": existing,
                "release_authorized": False,
                "duplicate": True,
            }
        # 3. Find an active authorized pickup person.
        authorized_result = await (
            sb.table("authorized_pickups")
            .select("id, person_name, phone")
            .eq("school_id", str(school_id))
            .eq("student_id", str(request.student_id))
            .eq("is_active", True)
            .execute()
        )

        submitted_name = request.picked_by_name.strip()
        submitted_phone = (
            request.picked_by_phone.strip()
            if request.picked_by_phone
            else None
        )

        if not submitted_name:
            raise HTTPException(
                status_code=422,
                detail="Pickup person's name cannot be blank",
            )

        # 3. Match name and, when supplied, phone.
        matching_pickup = None

        for person in authorized_result.data or []:
            name_matches = (
                person["person_name"].strip().casefold()
                == submitted_name.casefold()
            )

            phone_matches = (
                bool(submitted_phone)
                and bool(person.get("phone"))
                and person["phone"].strip() == submitted_phone
            )

            if name_matches and phone_matches:
                matching_pickup = person
                break

        is_authorized = matching_pickup is not None
        is_unusual = not is_authorized

        # 4. Prepare the event using trusted backend values.
        event_data = {
            "school_id": str(school_id),
            "idempotency_key": str(request.idempotency_key),
            "student_id": str(request.student_id),
            "picked_by_name": submitted_name,
            "picked_by_phone": submitted_phone,
            "authorized_pickup_id": (
                matching_pickup["id"]
                if matching_pickup
                else None
            ),
            "is_authorized": is_authorized,
            "is_unusual": is_unusual,
            "flag_reason": (
                None
                if is_authorized
                else "Pickup person is not on the active authorized pickup list"
            ),
            "recorded_by": str(user.id),
        }

        # 5. Save the pickup attempt.
        try:
            insert_result = await (
                sb.table("pickup_events")
                .insert(event_data)
                .execute()
            )

        except Exception:
            # A simultaneous request may have inserted the same key.
            duplicate_result = await (
                sb.table("pickup_events")
                .select("*")
                .eq("school_id", str(school_id))
                .eq("idempotency_key", str(request.idempotency_key))
                .limit(1)
                .execute()
            )

            if duplicate_result.data:
                existing = duplicate_result.data[0]

                if not same_pickup_request(existing):
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "This idempotency key was already used "
                            "for a different pickup request"
                        ),
                    )

                return {
                    "assistant": "reception",
                    "message": "Pickup attempt was already recorded",
                    "event": existing,
                    "release_authorized": False,
                    "duplicate": True,
                }

            raise

        if not insert_result.data:
            raise HTTPException(
                status_code=500,
                detail="Pickup event could not be recorded",
            )

        return {
            "assistant": "reception",
            "message": "Pickup attempt recorded",
            "event": insert_result.data[0],
            "release_authorized": False,
            "duplicate": False,
        }


    except HTTPException:
        raise

    except Exception:
        logger.exception("Unable to record Reception pickup event")
        raise HTTPException(
            status_code=503,
            detail="Unable to record pickup event",
        )



@router.post("/reception/pickup-releases")
async def create_reception_pickup_release(
    request: PickupReleaseCreate,
    user: CurrentUser,
    school_id: SchoolContext,
):
    """Record an explicitly confirmed student handover."""

    if user.role not in {"staff", "school_admin", "super_admin"}:
        raise HTTPException(
            status_code=403,
            detail="Your role cannot release students",
        )

    if user.role == "staff":
        await require_assistant_access(user, "reception")

    if request.verification_method != "in_person_identity_check":
        raise HTTPException(
            status_code=422,
            detail="Unsupported verification method",
        )

    sb = get_supabase()

    try:
        # 1. Check whether this release request was already processed.
        existing_result = await (
            sb.table("pickup_releases")
            .select("*")
            .eq("school_id", str(school_id))
            .eq("idempotency_key", str(request.idempotency_key))
            .limit(1)
            .execute()
        )

        if existing_result.data:
            existing = existing_result.data[0]

            if existing["pickup_event_id"] != str(request.pickup_event_id):
                raise HTTPException(
                    status_code=409,
                    detail="This idempotency key was used for another release",
                )

            return {
                "assistant": "reception",
                "message": "Student release was already recorded",
                "release": existing,
                "duplicate": True,
            }

        # 2. Retrieve the pickup event within the selected school.
        event_result = await (
            sb.table("pickup_events")
            .select(
                "id, school_id, student_id, picked_by_name, "
                "picked_by_phone, authorized_pickup_id, "
                "is_authorized, is_unusual"
            )
            .eq("id", str(request.pickup_event_id))
            .eq("school_id", str(school_id))
            .limit(1)
            .execute()
        )

        if not event_result.data:
            raise HTTPException(
                status_code=404,
                detail="Pickup event not found in the selected school",
            )

        event = event_result.data[0]

        # 3. Reject unauthorized or unusual pickup attempts.
        if (
            not event["is_authorized"]
            or event["is_unusual"]
            or not event.get("authorized_pickup_id")
        ):
            raise HTTPException(
                status_code=403,
                detail="This pickup attempt is not eligible for normal release",
            )

        # 4. Recheck the guardian authorization.
        guardian_result = await (
            sb.table("authorized_pickups")
            .select("id, school_id, student_id, person_name, phone, is_active")
            .eq("id", event["authorized_pickup_id"])
            .eq("school_id", str(school_id))
            .eq("student_id", event["student_id"])
            .eq("is_active", True)
            .limit(1)
            .execute()
        )

        if not guardian_result.data:
            raise HTTPException(
                status_code=403,
                detail="Guardian authorization is no longer active",
            )

        guardian = guardian_result.data[0]

        # 5. Confirm that the original pickup details still match.
        if (
            guardian["person_name"].strip().casefold()
            != event["picked_by_name"].strip().casefold()
        ):
            raise HTTPException(
                status_code=403,
                detail="Pickup person does not match the current authorized guardian record",
            )

        if (
            not event.get("picked_by_phone")
            or not guardian.get("phone")
            or event["picked_by_phone"].strip() != guardian["phone"].strip()
        ):
            raise HTTPException(
                status_code=403,
                detail="Pickup phone is missing or does not match the authorized guardian record",
            )

        # 6. Prepare the actual handover audit record.
        release_data = {
            "school_id": str(school_id),
            "pickup_event_id": event["id"],
            "student_id": event["student_id"],
            "authorized_pickup_id": guardian["id"],
            "released_by": str(user.id),
            "verification_method": request.verification_method,
            "verification_notes": (
                request.verification_notes.strip()
                if request.verification_notes
                else None
            ),
            "idempotency_key": str(request.idempotency_key),
        }

        # 7. Save the release, handling simultaneous duplicate requests.
        try:
            insert_result = await (
                sb.table("pickup_releases")
                .insert(release_data)
                .execute()
            )

        except Exception:
            # First check whether this event was already released.
            released_result = await (
                sb.table("pickup_releases")
                .select("*")
                .eq("school_id", str(school_id))
                .eq("pickup_event_id", str(request.pickup_event_id))
                .limit(1)
                .execute()
            )

            if released_result.data:
                existing = released_result.data[0]

                if existing["idempotency_key"] == str(request.idempotency_key):
                    return {
                        "assistant": "reception",
                        "message": "Student release was already recorded",
                        "release": existing,
                        "duplicate": True,
                    }

                raise HTTPException(
                    status_code=409,
                    detail="This pickup event has already been released",
                )

            raise

        if not insert_result.data:
            raise HTTPException(
                status_code=500,
                detail="Student release could not be recorded",
            )

        return {
            "assistant": "reception",
            "message": "Student handover recorded successfully",
            "release": insert_result.data[0],
            "duplicate": False,
        }

    except HTTPException:
        raise

    except Exception:
        logger.exception("Unable to record Reception student release")
        raise HTTPException(
            status_code=503,
            detail="Unable to record student release",
        )

@router.post(
    "/transport/gps/devices",
    status_code=status.HTTP_201_CREATED,
)
async def register_transport_gps_device(
    payload: TransportGPSDeviceCreate,
    school_id: SchoolContext,
    response: Response,
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    """Register a GPS device and return its secret token once."""

    await require_transport_management_access(user, school_id)

    staff_member_id = payload.staff_member_id

    if payload.device_type == "driver_phone":
        if user.role == "staff":
            sb = get_supabase()

            try:
                staff_result = await (
                    sb.table("staff_members")
                    .select("id, department, is_active")
                    .eq("profile_id", str(user.id))
                    .eq("school_id", str(school_id))
                    .eq("is_active", True)
                    .limit(2)
                    .execute()
                )
            except Exception:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Unable to identify your Transport staff record",
                )

            staff_records = staff_result.data or []

            if len(staff_records) != 1:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Your active Transport staff record is missing or ambiguous",
                )

            staff_record = staff_records[0]
            department = (
                staff_record.get("department") or ""
            ).strip().casefold()

            if (
                staff_record.get("is_active") is not True
                or department != "transport"
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only active Transport staff can register a driver phone",
                )

            staff_member_id = UUID(str(staff_record["id"]))

        else:
            if staff_member_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="School Admin or Super Admin must select a Transport staff member",
                )

            sb = get_supabase()

            try:
                selected_staff_result = await (
                    sb.table("staff_members")
                    .select("id, department, is_active")
                    .eq("id", str(staff_member_id))
                    .eq("school_id", str(school_id))
                    .eq("is_active", True)
                    .limit(2)
                    .execute()
                )
            except Exception:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Unable to verify the selected Transport staff member",
                )

            selected_staff_records = selected_staff_result.data or []

            if len(selected_staff_records) != 1:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Selected staff member is missing, inactive, or belongs to another school",
                )

            selected_department = (
                selected_staff_records[0].get("department") or ""
            ).strip().casefold()

            if (
                selected_staff_records[0].get("is_active") is not True
                or selected_department != "transport"
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Selected staff member must belong to the active Transport department",
                )
    # Generate a strong device credential.
    device_token = secrets.token_urlsafe(32)

    # Store only its SHA-256 hash.
    token_hash = hashlib.sha256(
        device_token.encode("utf-8")
    ).hexdigest()

    sb = get_supabase()

    try:
        result = await (
            sb.table("bus_tracking_devices")
            .insert({
                "school_id": str(school_id),
                "device_type": payload.device_type,
                "device_name": payload.device_name,
                "route_id": str(payload.route_id) if payload.route_id else None,
            "staff_member_id": (
                str(staff_member_id)
                if staff_member_id else None
            ),
                "token_hash": token_hash,
            })
            .select(
                "id, school_id, device_type, device_name, "
                "route_id, staff_member_id, is_active, created_at"
            )
            .single()
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to register GPS device. Verify the route or staff assignment.",
        )

    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GPS device registration could not be confirmed",
        )

    response.headers["Cache-Control"] = "no-store"

    return {
        "device": result.data,
        "device_token": device_token,
        "token_warning": (
            "Copy this token now. It will not be shown again."
        ),
    }

@router.post(
    "/transport/gps/locations",
    status_code=status.HTTP_201_CREATED,
)
async def receive_transport_gps_location(
    payload: TransportGPSLocationCreate,
    device: dict = Depends(get_authenticated_gps_device),
) -> dict:
    """Receive a GPS location from an authenticated tracking device."""

    # The authenticated device determines school and device identity.
    # Never trust these values from the request body.
    location_data = {
        "school_id": device["school_id"],
        "device_id": device["id"],
        "route_id": str(payload.route_id),
        "lat": payload.lat,
        "lng": payload.lng,
        "speed_kmh": payload.speed_kmh,
    }

    # Let PostgreSQL apply its timestamp default when none is supplied.
    if payload.recorded_at is not None:
        location_data["recorded_at"] = payload.recorded_at.isoformat()

    sb = get_supabase()

    try:
        result = await (
            sb.table("bus_locations")
            .insert(location_data)
            .select(
                "id, school_id, device_id, route_id, "
                "lat, lng, speed_kmh, recorded_at"
            )
            .single()
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "GPS location rejected. Verify the device, route, "
                "and active driver assignment."
            ),
        )

    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GPS location could not be confirmed",
        )

    return {"location": result.data}


@router.post(
    "/transport/gps/assignments",
    status_code=status.HTTP_201_CREATED,
)
async def create_transport_driver_assignment(
    payload: TransportDriverAssignmentCreate,
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    """Assign a registered driver phone to an active bus route."""

    await require_transport_management_access(user, school_id)

    sb = get_supabase()

    try:
        result = await (
            sb.table("bus_driver_assignments")
            .insert({
                "school_id": str(school_id),
                "route_id": str(payload.route_id),
                "staff_member_id": str(payload.staff_member_id),
                "device_id": str(payload.device_id),
                "starts_at": payload.starts_at.isoformat(),
                "created_by": str(user.id),
            })
            .select(
                "id, school_id, route_id, staff_member_id, "
                "device_id, starts_at, ends_at, created_by, "
                "ended_by, created_at"
            )
            .single()
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Driver assignment rejected. Verify that the phone, "
                "Transport staff member and route are active, and "
                "that no conflicting assignment exists."
            ),
        )

    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Driver assignment could not be confirmed",
        )

    return {"assignment": result.data}

@router.get("/transport/gps/assignments")
async def list_transport_driver_assignments(
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    """List driver assignments in the selected school."""

    await require_transport_management_access(user, school_id)

    sb = get_supabase()

    try:
        result = await (
            sb.table("bus_driver_assignments")
            .select(
                "id, school_id, route_id, staff_member_id, "
                "device_id, starts_at, ends_at, created_by, "
                "ended_by, created_at"
            )
            .eq("school_id", str(school_id))
            .order("starts_at", desc=True)
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve driver assignments",
        )

    return {"assignments": result.data or []}

@router.patch(
    "/transport/gps/assignments/{assignment_id}/close",
)
async def close_transport_driver_assignment(
    assignment_id: UUID,
    payload: TransportDriverAssignmentClose,
    school_id: SchoolContext,
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    """Close an active driver-to-bus assignment without deleting history."""

    await require_transport_management_access(user, school_id)

    sb = get_supabase()

    try:
        result = await (
            sb.table("bus_driver_assignments")
            .update({
                "ends_at": payload.ends_at.isoformat(),
                "ended_by": str(user.id),
            })
            .eq("id", str(assignment_id))
            .eq("school_id", str(school_id))
            .is_("ends_at", "null")
            .select(
                "id, school_id, route_id, staff_member_id, "
                "device_id, starts_at, ends_at, created_by, "
                "ended_by, created_at"
            )
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Unable to close the assignment. Verify the end time "
                "and that the assignment is still active."
            ),
        )

    assignments = result.data or []

    if not assignments:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active driver assignment not found in this school",
        )

    return {"assignment": assignments[0]}
