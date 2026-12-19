"""Resolve the school scope for Operations endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status

from app.core.auth import CurrentUser
from app.core.supabase import get_supabase


async def get_school_context(
    user: CurrentUser,
    x_school_id: UUID | None = Header(default=None, alias="X-School-ID"),
) -> UUID:
    """Return the authorized school ID for this request."""

    if user.role == "super_admin":
        if x_school_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Super Admin must select a school using X-School-ID",
            )

        sb = get_supabase()
        try:
            result = await (
                sb.table("schools")
                .select("id, is_active")
                .eq("id", str(x_school_id))
                .maybe_single()
                .execute()
            )
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to verify selected school",
            )

        school = result.data if result else None

        if not school or school.get("is_active") is not True:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected school not found or inactive",
            )

        return UUID(str(school["id"]))

    if user.school_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is not assigned to a school",
        )

    if x_school_id is not None and x_school_id != user.school_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot access another school's data",
        )

    return user.school_id


SchoolContext = Annotated[UUID, Depends(get_school_context)]
