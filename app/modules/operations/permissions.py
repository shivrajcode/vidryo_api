# # Check role and school access


# from fastapi import HTTPException, status

# from app.core.auth import User


# # Roles recognized by Vidyro
# VALID_ROLES = {
#     "student",
#     "parent",
#     "teacher",
#     "staff",
#     "admin",
#     "school_admin",
#     "super_admin",
# }

# # Which roles can access each assistant
# ASSISTANT_PERMISSIONS = {
#     "transport": {
#         "student",
#         "parent",
#         "teacher",
#         "staff",
#         "admin",
#         "school_admin",
#         "super_admin",
#     },
#     "reception": {
#         "student",
#         "parent",
#         "teacher",
#         "staff",
#         "admin",
#         "school_admin",
#         "super_admin",
#     },
#     "library": {
#         "student",
#         "parent",
#         "teacher",
#         "staff",
#         "admin",
#         "school_admin",
#         "super_admin",
#     },
#     "canteen": {
#         "student",
#         "parent",
#         "teacher",
#         "staff",
#         "admin",
#         "school_admin",
#         "super_admin",
#     },
# }


# def require_assistant_access(
#     user: User,
#     assistant: str,
# ) -> None:
#     """
#     Check whether a user can access an Operations Assistant.

#     This checks assistant-level access only.
#     Individual endpoints must still enforce school,
#     student, parent-child, and record-level permissions.
#     """

#     allowed_roles = ASSISTANT_PERMISSIONS.get(assistant)

#     if allowed_roles is None:
#         raise HTTPException(
#             status_code=status.HTTP_404_NOT_FOUND,
#             detail="Assistant not found",
#         )

#     if user.role not in VALID_ROLES:
#         raise HTTPException(
#             status_code=status.HTTP_403_FORBIDDEN,
#             detail="Unknown user role",
#         )

#     if user.role not in allowed_roles:
#         raise HTTPException(
#             status_code=status.HTTP_403_FORBIDDEN,
#             detail="You are not allowed to access this assistant",
#         )

#     # Normal school users must have a school assigned.
#     if user.role != "super_admin" and user.school_id is None:
#         raise HTTPException(
#             status_code=status.HTTP_403_FORBIDDEN,
#             detail="Your account is not assigned to a school",
#         )



"""Role- and department-based permissions for Operations Assistants."""

from fastapi import HTTPException, status

from app.core.auth import User
from app.core.supabase import get_supabase


VALID_ROLES = {
    "super_admin",
    "school_admin",
    "teacher",
    "staff",
    "accountant",
    "parent",
    "student",
}

# Roles with fixed assistant access.
ASSISTANT_PERMISSIONS = {
    "student": {
        "transport",
        "library",
        "canteen",
    },
    "parent": {
        "transport",
        "reception",
        "library",
        "canteen",
    },
    "teacher": {
        "transport",
        "library",
        "canteen",
    },
    "school_admin": {
        "transport",
        "reception",
        "library",
        "canteen",
    },
    "super_admin": {
        "transport",
        "reception",
        "library",
        "canteen",
    },
}

# Staff can access only the assistant matching their department.
STAFF_DEPARTMENT_ACCESS = {
    "transport": "transport",
    "reception": "reception",
    "library": "library",
    "canteen": "canteen",
}


async def require_assistant_access(user: User, assistant: str) -> None:
    """Verify whether a user can access a specific Operations Assistant."""

    if assistant not in STAFF_DEPARTMENT_ACCESS:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Assistant not found",
        )

    if user.role not in VALID_ROLES:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Unknown user role",
        )

    # Every non-super-admin account must belong to a school.
    if user.role != "super_admin" and user.school_id is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Your account is not assigned to a school",
        )

    # Staff access must be verified against the database.
    if user.role == "staff":
        sb = get_supabase()

        try:
            result = await (
                sb.table("staff_members")
                .select("department")
                .eq("profile_id", str(user.id))
                .eq("school_id", str(user.school_id))
                .limit(2)
                .execute()
            )
        except Exception:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "Unable to verify staff department",
            )

        records = result.data or []

        # Deny access if there is no unique staff record.
        if len(records) != 1:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Staff record missing or ambiguous",
            )

        department = (records[0].get("department") or "").strip().casefold()

        if not department:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "No department assigned to your staff account",
            )

        allowed_assistant = STAFF_DEPARTMENT_ACCESS.get(department)

        if allowed_assistant != assistant:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Your department cannot access this assistant",
            )

        return

    # All other roles use their fixed permission list.
    allowed_assistants = ASSISTANT_PERMISSIONS.get(user.role, set())

    if assistant not in allowed_assistants:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Your role cannot access this assistant",
        )
