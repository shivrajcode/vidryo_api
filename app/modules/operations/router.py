# # """Transport, reception, library and canteen assistants. Read-only, limited by role.
# # Owner: Anuj
# # Tables: transport_routes, route_stops, student_transport, boarding_events, bus_locations, authorized_pickups, pickup_events, library_books, library_loans, canteen_items, student_allergies, canteen_orders
# # """

# # from fastapi import APIRouter

# # from app.core.auth import CurrentUser

# # router = APIRouter()


# # @router.get("/")
# # async def module_info(user: CurrentUser) -> dict:
# #     # Placeholder: replace with this module's real endpoints.
# #     return {"module": "operations", "owner": "Anuj", "you": user.role}



# """Transport, reception, library and canteen assistants. Read-only, limited by role.
# Owner: Anuj
# """

# from fastapi import APIRouter, Depends

# from app.core.auth import CurrentUser, User
# from app.modules.operations.permissions import require_assistant_access

# router = APIRouter()


# def check_assistant_access(assistant: str):
#     """Check whether the logged-in user can access an assistant."""

#     def checker(user: CurrentUser) -> User:
#         require_assistant_access(user, assistant)
#         return user

#     return checker


# @router.get("/")
# async def module_info(user: CurrentUser) -> dict:
#     return {
#         "module": "operations",
#         "owner": "Anuj",
#         "you": user.role,
#         "assistants": [
#             "transport",
#             "reception",
#             "library",
#             "canteen",
#         ],
#         "access": "read-only",
#     }



"""Transport, reception, library and canteen assistants.
Read-only, limited by role and staff department.
Owner: Anuj
"""

from fastapi import APIRouter, Depends

from app.core.auth import CurrentUser, User
from app.modules.operations.permissions import require_assistant_access

router = APIRouter()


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


@router.get("/transport")
async def transport_access(
    user: User = Depends(check_assistant_access("transport")),
) -> dict:
    return {
        "assistant": "transport",
        "access": "granted",
        "role": user.role,
        "read_only": True,
    }


@router.get("/reception")
async def reception_access(
    user: User = Depends(check_assistant_access("reception")),
) -> dict:
    return {
        "assistant": "reception",
        "access": "granted",
        "role": user.role,
        "read_only": True,
    }


@router.get("/library")
async def library_access(
    user: User = Depends(check_assistant_access("library")),
) -> dict:
    return {
        "assistant": "library",
        "access": "granted",
        "role": user.role,
        "read_only": True,
    }


@router.get("/canteen")
async def canteen_access(
    user: User = Depends(check_assistant_access("canteen")),
) -> dict:
    return {
        "assistant": "canteen",
        "access": "granted",
        "role": user.role,
        "read_only": True,
    }
