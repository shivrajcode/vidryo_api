"""Transport, reception, library and canteen assistants. Read-only, limited by role.
Owner: Anuj
Tables: transport_routes, route_stops, student_transport, boarding_events, bus_locations, authorized_pickups, pickup_events, library_books, library_loans, canteen_items, student_allergies, canteen_orders
"""

from fastapi import APIRouter

from app.core.auth import CurrentUser

router = APIRouter()


@router.get("/")
async def module_info(user: CurrentUser) -> dict:
    # Placeholder: replace with this module's real endpoints.
    return {"module": "operations", "owner": "Anuj", "you": user.role}
