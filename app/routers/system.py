from fastapi import APIRouter

from app.core.auth import CurrentUser
from app.core.config import get_settings
from app.core.demo import DEMO_ACCOUNTS

router = APIRouter(tags=["System"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/config")
async def public_config() -> dict:
    """Public values the frontend needs to log in. Never return the secret key here.

    Demo accounts (for the one-click login buttons) are included only when
    APP_ENV=local and DEMO_PASSWORD is set, so they can never leak to production.
    """
    s = get_settings()
    body: dict = {"supabase_url": s.supabase_url, "supabase_publishable_key": s.supabase_publishable_key}
    if s.is_local and s.demo_password is not None:
        body["demo"] = {
            "password": s.demo_password.get_secret_value(),
            "accounts": [{"email": a.email, "label": a.label} for a in DEMO_ACCOUNTS],
        }
    return body


@router.get("/me")
async def me(user: CurrentUser) -> dict:
    return {
        "id": str(user.id),
        "school_id": str(user.school_id) if user.school_id else None,
        "role": user.role,
        "full_name": user.full_name,
        "preferred_language": user.preferred_language,
    }
