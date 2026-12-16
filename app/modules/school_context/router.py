
"""API routes for Super Admin school selection."""

from fastapi import APIRouter, HTTPException, status

from app.core.auth import CurrentUser
from app.core.supabase import get_supabase

from app.modules.school_context.schemas import (
    SchoolOption,
    SchoolSelectionRequest,
    SchoolSelectionResponse,
)
from app.modules.school_context.service import list_available_schools

router = APIRouter()


@router.get("/schools", response_model=list[SchoolOption])
async def get_available_schools(
    user: CurrentUser,
) -> list[SchoolOption]:
    """List active schools for Super Admin."""

    return await list_available_schools(user)


@router.post(
    "/select",
    response_model=SchoolSelectionResponse,
)
async def select_school(
    request: SchoolSelectionRequest,
    user: CurrentUser,
) -> SchoolSelectionResponse:
    """Validate a school selection for Super Admin."""

    if user.role != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Super Admin can select a school",
        )

    sb = get_supabase()

    try:
        result = await (
            sb.table("schools")
            .select("id, name")
            .eq("id", str(request.school_id))
            .eq("is_active", True)
            .limit(1)
            .execute()
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to verify the selected school",
        )

    schools = result.data or []

    if not schools:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="School not found or inactive",
        )

    school = schools[0]

    return SchoolSelectionResponse(
        selected_school_id=school["id"],
        selected_school_name=school["name"],
        message="School selection validated successfully",
    )
