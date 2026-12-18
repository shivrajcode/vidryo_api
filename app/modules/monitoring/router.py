"""AI usage/cost/latency monitoring, shared test runner, performance measurements.
Owner: Raj Krishna
Tables: ai_requests (read), test_cases, test_runs, perf_measurements
"""

from fastapi import APIRouter

from app.core.auth import CurrentUser

router = APIRouter()


@router.get("/")
async def module_info(user: CurrentUser) -> dict:
    # Placeholder: replace with this module's real endpoints.
    return {"module": "monitoring", "owner": "Raj Krishna", "you": user.role}
