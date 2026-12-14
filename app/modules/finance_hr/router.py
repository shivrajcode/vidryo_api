"""Finance and HR draft assistant. Draft-only with human approval; totals computed by code.
Owner: Rojesh
Tables: drafts, bank_transactions, staff_leaves, payroll_runs, payroll_items, substitute_assignments
"""

from fastapi import APIRouter

from app.core.auth import CurrentUser

router = APIRouter()


@router.get("/")
async def module_info(user: CurrentUser) -> dict:
    # Placeholder: replace with this module's real endpoints.
    return {"module": "finance_hr", "owner": "Rojesh", "you": user.role}
