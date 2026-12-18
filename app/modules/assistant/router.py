"""Parent and student assistant (EN / NE / Roman NE) over the user's own attendance, fees, homework, exams, notices.
Owner: Samir
Tables: core tables (read-only)
"""

from fastapi import APIRouter

from app.core.auth import CurrentUser

router = APIRouter()


@router.get("/")
async def module_info(user: CurrentUser) -> dict:
    # Placeholder: replace with this module's real endpoints.
    return {"module": "assistant", "owner": "Samir", "you": user.role}
