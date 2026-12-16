
"""Resolve and validate the school context for API requests."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status

from app.core.auth import CurrentUser, User
from app.core.supabase import get_supabase


async def get_school_context(
    user: CurrentUser,
    requested_school_id: Annotated[
        UUID | None,
        Header(alias="X-School-ID"),
    ] = None,
) -> UUID:
    """Return the authorized school ID for this request."""

    # Super Admin must explicitly select a school.
    if user.role == "super_admin":
        if requested_school_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please select a school first",
            )

        school_id = requested_school_id

    else:
        # Ordinary users must use their profile's school.
        if user.school_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account is not assigned to a school",
            )

        # They cannot override their school through a request header.
        if (
            requested_school_id is not None
            and requested_school_id != user.school_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You cannot select another school's data",
            )

        school_id = user.school_id

    # Verify that the selected school exists and is active.
    sb = get_supabase()

    try:
        result = await (
            sb.table("schools")
            .select("id")
            .eq("id", str(school_id))
            .eq("is_active", True)
            .limit(1)
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to verify the selected school",
        )

    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected school does not exist or is inactive",
        )

    return school_id


SchoolContext = Annotated[UUID, Depends(get_school_context)]
