import os
from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel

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
    APP_ENV=local and DEMO_PASSWORD is set, and never on Vercel: the deployed site
    is public, so a copied local .env there must not publish the password.
    """
    response.headers["Cache-Control"] = "no-store"
    s = get_settings()
    body: dict = {"supabase_url": s.supabase_url, "supabase_publishable_key": s.supabase_publishable_key}
    # Settings defaults to local, so require an explicit opt-in for demo credentials.
    password = s.demo_password.get_secret_value() if s.demo_password else ""
    on_vercel = bool(os.environ.get("VERCEL"))  # set by Vercel itself on every deployment
    if s.is_local and not on_vercel and "app_env" in s.model_fields_set and password.strip():
        body["demo"] = {
            "password": password,
            "accounts": [
                {"email": a.email, "label": a.label, "role": a.role, "school_code": a.school} for a in DEMO_ACCOUNTS
            ],
        }
    return body


class SchoolChoice(BaseModel):
    id: str
    name: str
    code: str
    address: str | None


@router.get("/schools")
async def find_schools(q: Annotated[str, Query(min_length=2, max_length=80)]) -> list[SchoolChoice]:
    """School search for the sign-in form, so it works without a login.

    Returns a few active schools by name or code, never the whole list or any
    counts. Choosing a school gives no access: that always comes from the profile.
    """
    # These characters have a meaning in the filter; none of them belong in a school name.
    words = "".join(" " if c in '"\\%_*' else c for c in q).split()
    text = " ".join(words)
    if len(text) < 2:
        return []
    rows = (
        await get_supabase().table("schools").select("id, name, code, address").eq("is_active", True)
        .or_(f'name.ilike."%{text}%",code.ilike."%{text}%"').order("name").limit(8).execute()
    ).data
    return [SchoolChoice(**r) for r in rows or []]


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
