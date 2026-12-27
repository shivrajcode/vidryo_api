"""Finance and HR draft assistant. Draft-only with human approval; totals by code.
Owner: Rojesh
Tables: drafts, bank_transactions, staff_leaves, payroll_runs, payroll_items, substitute_assignments
"""

from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.core.auth import CurrentUser
from app.modules.ai_layer.dependencies import Gateway
from app.modules.finance_hr import tools as _tools  # noqa: F401  registers gateway tools
from app.modules.finance_hr.repository import FinanceHrRepository
from app.modules.finance_hr.schemas import (
    AskIn,
    AskOut,
    BankMatchIn,
    DefaultersOut,
    DraftCreateOut,
    DraftOut,
    FeeDuesOut,
    FeeReminderIn,
    LeaveCoverIn,
    PayrollPreflightIn,
    ReviewIn,
    VoucherIn,
)
from app.modules.finance_hr.service import FinanceHrService

router = APIRouter()


def get_service(request: Request, gateway: Gateway) -> FinanceHrService:
    return FinanceHrService(FinanceHrRepository(request.app.state.supabase), gateway)


Service = Annotated[FinanceHrService, Depends(get_service)]


@router.get("/fees/dues", response_model=FeeDuesOut)
async def fee_dues(
    user: CurrentUser,
    svc: Service,
    search: str | None = None,
    class_name: str | None = None,
    title: str | None = None,
    bucket: Literal["not_due", "under_1m", "1_to_3m", "over_3m"] | None = None,
    fee_status: Literal["unpaid", "partial"] | None = None,
    min_amount: Decimal | None = Query(default=None, ge=0),
    max_amount: Decimal | None = Query(default=None, ge=0),
    sort_by: Literal[
        "student_name", "student_code", "class_name", "title", "due_date",
        "days_overdue", "amount_due", "status",
    ] = "due_date",
    sort_dir: Literal["asc", "desc"] = "asc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> FeeDuesOut:
    return await svc.list_fee_dues(
        user,
        search=search,
        class_name=class_name,
        title=title,
        bucket=bucket,
        fee_status=fee_status,
        min_amount=min_amount,
        max_amount=max_amount,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.get("/")
async def module_info(user: CurrentUser) -> dict:
    return {
        "module": "finance_hr",
        "owner": "Rojesh",
        "you": user.role,
        "rules": [
            "Money totals are calculated by code",
            "Drafts need human approval",
            "No auto-post to ledger, no receipt delete, no closed-day reopen",
        ],
    }


@router.post("/ask", response_model=AskOut)
async def ask(body: AskIn, user: CurrentUser, svc: Service) -> AskOut:
    return await svc.ask(user, body.question, body.language)


@router.get("/defaulters", response_model=DefaultersOut)
async def defaulters(
    user: CurrentUser,
    svc: Service,
    bucket: str = "over_3m",
    class_name: str | None = None,
) -> DefaultersOut:
    return await svc.list_defaulters(user, bucket=bucket, class_name=class_name)


@router.post("/drafts/fee-reminder", response_model=DraftCreateOut)
async def fee_reminder(body: FeeReminderIn, user: CurrentUser, svc: Service) -> DraftCreateOut:
    return await svc.draft_fee_reminder(user, body)


@router.post("/drafts/voucher", response_model=DraftCreateOut)
async def voucher(body: VoucherIn, user: CurrentUser, svc: Service) -> DraftCreateOut:
    return await svc.draft_voucher(user, body)


@router.post("/drafts/bank-match", response_model=DraftCreateOut)
async def bank_match(body: BankMatchIn, user: CurrentUser, svc: Service) -> DraftCreateOut:
    return await svc.draft_bank_match(user, body)


@router.post("/payroll/preflight")
async def payroll_preflight(body: PayrollPreflightIn, user: CurrentUser, svc: Service) -> dict:
    return await svc.payroll_preflight(user, body)


@router.post("/drafts/leave-cover", response_model=DraftCreateOut)
async def leave_cover(body: LeaveCoverIn, user: CurrentUser, svc: Service) -> DraftCreateOut:
    return await svc.draft_leave_cover(user, body)


@router.get("/drafts", response_model=list[DraftOut])
async def list_drafts(user: CurrentUser, svc: Service) -> list[DraftOut]:
    return await svc.list_drafts(user)


@router.post("/drafts/{draft_id}/approve", response_model=DraftOut)
async def approve(draft_id: UUID, body: ReviewIn, user: CurrentUser, svc: Service) -> DraftOut:
    return await svc.approve(user, draft_id, body.note)


@router.post("/drafts/{draft_id}/reject", response_model=DraftOut)
async def reject(draft_id: UUID, body: ReviewIn, user: CurrentUser, svc: Service) -> DraftOut:
    return await svc.reject(user, draft_id, body.note)
