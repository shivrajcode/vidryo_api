from fastapi import APIRouter, Response

from app.core.auth import CurrentUser
from app.core.config import get_settings
from app.core.demo import DEMO_ACCOUNTS
from app.core.supabase import get_supabase

router = APIRouter(tags=["System"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/config")
async def public_config(response: Response) -> dict:
    """Public values the frontend needs to log in. Never return the secret key here.

    Demo accounts (for the one-click login buttons) are included only when
    APP_ENV=local and DEMO_PASSWORD is set, so they can never leak to production.
    """
    response.headers["Cache-Control"] = "no-store"
    s = get_settings()
    body: dict = {"supabase_url": s.supabase_url, "supabase_publishable_key": s.supabase_publishable_key}
    # Settings defaults to local, so require an explicit opt-in for demo credentials.
    password = s.demo_password.get_secret_value() if s.demo_password else ""
    if s.is_local and "app_env" in s.model_fields_set and password.strip():
        body["demo"] = {
            "password": password,
            "accounts": [{"email": a.email, "label": a.label} for a in DEMO_ACCOUNTS],
        }
    return body


@router.get("/me")
async def me(user: CurrentUser) -> dict:
    school_name = None
    if user.school_id:
        res = await get_supabase().table("schools").select("name").eq("id", str(user.school_id)).limit(1).execute()
        school_name = res.data[0]["name"] if res.data else None
    return {
        "id": str(user.id),
        "school_id": str(user.school_id) if user.school_id else None,
        "school_name": school_name,
        "role": user.role,
        "full_name": user.full_name,
        "preferred_language": user.preferred_language,
    }
