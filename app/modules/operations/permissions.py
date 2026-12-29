# Check role and school access
"""Role- and department-based permissions for Operations Assistants."""

from fastapi import HTTPException, status

from app.core.auth import User
from app.core.supabase import get_supabase
from uuid import UUID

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


async def require_transport_management_access(
    user: User,
    school_id: UUID,
) -> None:
    """Allow only school administrators and active Transport staff to manage GPS."""

    # Super Admin access is scoped by the validated SchoolContext dependency.
    if user.role == "super_admin":
        return

    # School Admin can manage GPS only within their own school.
    if user.role == "school_admin":
        if user.school_id != school_id:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "You cannot manage transport devices for another school",
            )
        return

    # Only active Transport department staff can manage GPS.
    if user.role != "staff" or user.school_id != school_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You are not allowed to manage transport tracking",
        )

    sb = get_supabase()

    try:
        result = await (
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
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Unable to verify Transport staff permissions",
        )

    records = result.data or []

    if len(records) != 1 or records[0].get("is_active") is not True:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Active staff record missing, inactive, or ambiguous",
        )

    department = (
        records[0].get("department") or ""
    ).strip().casefold()

    if department != "transport":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only Transport department staff can manage GPS tracking",
        )
