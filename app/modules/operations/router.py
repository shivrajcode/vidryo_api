# """Transport, reception, library and canteen assistants. Read-only, limited by role.
# Owner: Anuj
# Tables: transport_routes, route_stops, student_transport, boarding_events, bus_locations, authorized_pickups, pickup_events, library_books, library_loans, canteen_items, student_allergies, canteen_orders
# """

# from fastapi import APIRouter

# from app.core.auth import CurrentUser

# from app.modules.operations.permissions import require_assistant_access

# router = APIRouter()


# @router.get("/")
# async def module_info(user: CurrentUser) -> dict:
#     # Placeholder: replace with this module's real endpoints.
#     return {"module": "operations", "owner": "Anuj", "you": user.role}



"""Transport, reception, library and canteen assistants.
Read-only, limited by role.
Owner: Anuj
"""

from fastapi import APIRouter, Depends

from app.core.auth import CurrentUser, User
from app.modules.operations.permissions import require_assistant_access

router = APIRouter()


def check_assistant_access(assistant: str):
    """Check whether the logged-in user can access an assistant."""

    def checker(user: CurrentUser) -> User:
        require_assistant_access(user, assistant)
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
        "access": "read-only",
    }
