"""AI request routing (no-AI / rule / AI), PII masking, role permissions, cost meter, report-card comments.
Owner: Shivraj
Tables: ai_models, ai_tools, ai_role_permissions, school_ai_limits, ai_requests, report_card_comments
"""

from fastapi import APIRouter

from app.core.auth import CurrentUser

router = APIRouter()


@router.get("/")
async def module_info(user: CurrentUser) -> dict:
    # Placeholder: replace with this module's real endpoints.
    return {"module": "ai_layer", "owner": "Shivraj", "you": user.role}
