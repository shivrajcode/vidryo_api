"""Rule-based notifications: attendance not marked, student absent, fee due. No duplicates (dedupe_key).
Owner: Samir
Tables: notifications
"""

from fastapi import APIRouter

from app.core.auth import CurrentUser

router = APIRouter()


@router.get("/")
async def module_info(user: CurrentUser) -> dict:
    # Placeholder: replace with this module's real endpoints.
    return {"module": "notifications", "owner": "Samir", "you": user.role}
