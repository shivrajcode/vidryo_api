# Check role and school access


from fastapi import HTTPException, status

from app.core.auth import User


# Roles recognized by Vidyro
VALID_ROLES = {
    "student",
    "parent",
    "teacher",
    "staff",
    "admin",
    "school_admin",
    "super_admin",
}

# Which roles can access each assistant
ASSISTANT_PERMISSIONS = {
    "transport": {
        "student",
        "parent",
        "teacher",
        "staff",
        "admin",
        "school_admin",
        "super_admin",
    },
    "reception": {
        "student",
        "parent",
        "teacher",
        "staff",
        "admin",
        "school_admin",
        "super_admin",
    },
    "library": {
        "student",
        "parent",
        "teacher",
        "staff",
        "admin",
        "school_admin",
        "super_admin",
    },
    "canteen": {
        "student",
        "parent",
        "teacher",
        "staff",
        "admin",
        "school_admin",
        "super_admin",
    },
}


def require_assistant_access(
    user: User,
    assistant: str,
) -> None:
    """
    Check whether a user can access an Operations Assistant.

    This checks assistant-level access only.
    Individual endpoints must still enforce school,
    student, parent-child, and record-level permissions.
    """

    allowed_roles = ASSISTANT_PERMISSIONS.get(assistant)

    if allowed_roles is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assistant not found",
        )

    if user.role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unknown user role",
        )

    if user.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to access this assistant",
        )

    # Normal school users must have a school assigned.
    if user.role != "super_admin" and user.school_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is not assigned to a school",
        )
