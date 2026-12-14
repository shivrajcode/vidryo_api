from fastapi import APIRouter

from app.core.auth import CurrentUser
from app.core.config import get_settings

router = APIRouter(tags=["System"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/config")
async def public_config() -> dict:
    """Public values the frontend needs to log in. Never return the secret key here."""
    s = get_settings()
    return {"supabase_url": s.supabase_url, "supabase_publishable_key": s.supabase_publishable_key}


@router.get("/me")
async def me(user: CurrentUser) -> dict:
    return {
        "id": str(user.id),
        "school_id": str(user.school_id) if user.school_id else None,
        "role": user.role,
        "full_name": user.full_name,
        "preferred_language": user.preferred_language,
    }
