
"""Database operations for Super Admin school selection."""

from fastapi import HTTPException, status

from app.core.auth import User
from app.core.supabase import get_supabase
from app.modules.school_context.schemas import SchoolOption


async def list_available_schools(user: User) -> list[SchoolOption]:
    """Return active schools to an authenticated Super Admin."""

    if user.role != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Super Admin can view the school directory",
        )

    sb = get_supabase()

    try:
        result = await (
            sb.table("schools")
            .select("id, name, code")
            .eq("is_active", True)
            .order("name")
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve the school directory",
        )

    return [
        SchoolOption(
            id=school["id"],
            name=school["name"],
            code=school["code"],
        )
        for school in (result.data or [])
    ]
