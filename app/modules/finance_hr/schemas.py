"""Pydantic models for finance_hr (owner: Rojesh)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    language: Literal["en", "ne", "roman_ne"] = "en"


class AskOut(BaseModel):
    answer: str
    route: str
    tool_key: str
    request_id: UUID | None = None
    worked_out: list[str] = Field(default_factory=list)
    draft_id: UUID | None = None
    kind: Literal["answer", "draft", "refused"] = "answer"


class DefaulterRow(BaseModel):
    student_id: UUID
    student_name: str
    student_code: str
    class_name: str | None = None
    invoice_id: UUID
    title: str
    amount_due: Decimal
    due_date: date
    days_overdue: int
    bucket: Literal["under_1m", "1_to_3m", "over_3m"]


class DefaultersOut(BaseModel):
    count: int
    total_due: Decimal
    rows: list[DefaulterRow]
    worked_out: list[str]


class FeeReminderIn(BaseModel):
    bucket: Literal["under_1m", "1_to_3m", "over_3m"] = "1_to_3m"
    language: Literal["en", "ne", "roman_ne"] = "ne"
    class_name: str | None = None


class VoucherIn(BaseModel):
    voucher_type: Literal["PV", "JV", "RV", "CV"] = "PV"
    amount: Decimal = Field(gt=0)
    debit_account: str = "Utilities"
    credit_account: str = "eSewa"
    narration: str = "Expense payment"
    txn_date: date | None = None


class BankMatchIn(BaseModel):
    note: str = "Match bank lines against fee payments"


class PayrollPreflightIn(BaseModel):
    month: date  # first day of month


class LeaveCoverIn(BaseModel):
    leave_id: UUID | None = None
    staff_name: str | None = None
    days: int = Field(default=3, ge=1, le=30)
    leave_type: Literal["casual", "sick", "annual", "unpaid", "other"] = "casual"


class ReviewIn(BaseModel):
    note: str | None = None


class DraftOut(BaseModel):
    id: UUID
    module: str
    draft_type: str
    status: str
    content: dict[str, Any]
    computed_totals: dict[str, Any] | None = None
    created_at: datetime | None = None
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None


class DraftCreateOut(BaseModel):
    draft: DraftOut
    message: str
    worked_out: list[str] = Field(default_factory=list)
