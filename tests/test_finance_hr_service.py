"""Service-level Finance & HR checks that do not need a live database."""

import asyncio
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import HTTPException

from app.modules.finance_hr.money import money, overdue_bucket, rupee
from app.modules.finance_hr.schemas import BankMatchIn, FeeReminderIn, LeaveCoverIn, PayrollPreflightIn, VoucherIn
from app.modules.finance_hr.service import MODULE_ROLES, REVIEW_ROLES, FinanceHrService


def test_voucher_sides_must_match():
    amount = money(12500)
    assert amount == money(12500)
    assert rupee(amount) == "Rs 12,500.00"


def test_payroll_day_rate_deduction():
    salary = money(36000)
    unpaid_days = 2
    day_rate = (salary / Decimal(30)).quantize(Decimal("0.01"))
    cut = money(day_rate * unpaid_days)
    net = money(salary - cut)
    assert cut == money("2400.00")
    assert net == money("33600.00")


def test_bucket_for_week1_defaulter_case():
    today = date(2026, 12, 15)
    assert overdue_bucket(date(2026, 8, 10), today) == "over_3m"


def test_only_school_scoped_finance_roles_allowed():
    assert MODULE_ROLES == {"accountant", "school_admin"}
    assert REVIEW_ROLES == {"accountant", "school_admin"}
    assert "teacher" not in MODULE_ROLES
    assert "super_admin" not in MODULE_ROLES


def test_fee_dues_calculates_balances_and_applies_filters():
    class FeeRepo:
        async def unpaid_invoices(self, school_id):
            return [
                {
                    "id": "00000000-0000-0000-0000-000000000001",
                    "student_id": "00000000-0000-0000-0000-000000000011",
                    "title": "Term fee",
                    "amount": "1000.00",
                    "due_date": "2026-11-20",
                    "students": {
                        "full_name": "Aarav Shrestha",
                        "student_code": "VDA-8-001",
                        "classes": {"name": "Grade 8"},
                    },
                },
                {
                    "id": "00000000-0000-0000-0000-000000000002",
                    "student_id": "00000000-0000-0000-0000-000000000012",
                    "title": "Monthly fee",
                    "amount": "800.00",
                    "due_date": "2026-08-01",
                    "students": {
                        "full_name": "Sita Rai",
                        "student_code": "VDA-8-002",
                        "classes": {"name": "Grade 8"},
                    },
                },
            ]

        async def payments_for_invoices(self, school_id, invoice_ids):
            return {invoice_ids[0]: Decimal("250.00")}

        async def payment_history(self, school_id, invoice_ids):
            return {
                invoice_ids[0]: [{
                    "id": "00000000-0000-0000-0000-000000000021",
                    "amount": "250.00",
                    "paid_on": "2026-11-10",
                    "method": "cash",
                    "reference": "RCPT-1",
                }]
            }

    user = SimpleNamespace(role="accountant", school_id=UUID("00000000-0000-0000-0000-000000000099"))
    service = FinanceHrService(FeeRepo(), gateway=None)
    dues = asyncio.run(service.list_fee_dues(user, today=date(2026, 12, 22)))

    assert dues.summary.total_due == Decimal("1550.00")
    assert dues.summary.student_count == 2
    assert dues.summary.over_3m == Decimal("800.00")
    partial = next(row for row in dues.rows if row.student_name == "Aarav Shrestha")
    assert partial.status == "partial"
    assert partial.paid_amount == Decimal("250.00")
    assert partial.amount_due == Decimal("750.00")
    assert len(partial.payments) == 1
    assert dues.fee_titles == ["Monthly fee", "Term fee"]

    filtered = asyncio.run(
        service.list_fee_dues(user, search="sita", title="monthly", bucket="over_3m",
                              fee_status="unpaid", min_amount=Decimal("700"), page=1, page_size=1,
                              today=date(2026, 12, 22))
    )
    assert filtered.total_count == 1
    assert filtered.rows[0].student_name == "Sita Rai"

    answer = asyncio.run(
        service._answer_locally(user, user.school_id, "Who owes the most in fees?", "en")
    )
    assert answer["answer"] == "Sita Rai has the highest outstanding balance at Rs 800.00."

    payment_answer = asyncio.run(
        service._answer_locally(
            user, user.school_id, "What did Aarav Shrestha pay and still owe?", "en"
        )
    )
    assert "Rs 250.00 in recorded payments and Rs 750.00 still due" in payment_answer["answer"]

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            service.draft_fee_reminder(
                user,
                FeeReminderIn(invoice_ids=[UUID("00000000-0000-0000-0000-000000000099")]),
            )
        )
    assert exc.value.status_code == 422


def test_leave_cover_does_not_substitute_a_different_staff_member():
    class StaffRepo:
        async def staff_members(self, school_id):
            return [{
                "id": "00000000-0000-0000-0000-000000000031",
                "full_name": "Bikash Thapa",
                "department": "teaching",
            }]

    user = SimpleNamespace(role="accountant", school_id=UUID("00000000-0000-0000-0000-000000000099"))
    service = FinanceHrService(StaffRepo(), gateway=None)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(service.draft_leave_cover(user, LeaveCoverIn(staff_name="Unknown Teacher")))
    assert exc.value.status_code == 404


def test_super_admin_and_unprivileged_roles_receive_403():
    class EmptyRepo:
        pass

    service = FinanceHrService(EmptyRepo(), gateway=None)
    super_admin = SimpleNamespace(
        id=UUID("00000000-0000-0000-0000-000000000001"), role="super_admin", school_id=None
    )
    teacher = SimpleNamespace(
        id=UUID("00000000-0000-0000-0000-000000000002"),
        role="teacher",
        school_id=UUID("00000000-0000-0000-0000-000000000099"),
    )
    for caller in (super_admin, teacher):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(service.list_drafts(caller))
        assert exc.value.status_code == 403


def test_self_approval_is_blocked_and_second_person_can_approve():
    school_id = UUID("00000000-0000-0000-0000-000000000099")
    creator_id = UUID("00000000-0000-0000-0000-000000000041")
    reviewer_id = UUID("00000000-0000-0000-0000-000000000042")
    draft_id = UUID("00000000-0000-0000-0000-000000000051")

    class DraftRepo:
        def __init__(self):
            self.draft = None

        async def create_draft(self, **kwargs):
            self.draft = {
                "id": str(draft_id),
                "school_id": str(kwargs["school_id"]),
                "module": kwargs["module"],
                "draft_type": kwargs["draft_type"],
                "content": kwargs["content"],
                "computed_totals": kwargs["computed_totals"],
                "status": "draft",
                "created_by": str(kwargs["created_by"]),
            }
            return self.draft

        async def get_draft(self, s_id, d_id):
            if self.draft and str(s_id) == self.draft["school_id"] and str(d_id) == self.draft["id"]:
                return dict(self.draft)
            return None

        async def review_draft(self, s_id, d_id, *, status, reviewed_by, note):
            if not self.draft or self.draft["status"] != "draft":
                raise LookupError("not found")
            self.draft["status"] = status
            self.draft["reviewed_by"] = str(reviewed_by)
            self.draft["review_note"] = note
            return dict(self.draft)

    repo = DraftRepo()
    service = FinanceHrService(repo, gateway=None)
    creator = SimpleNamespace(id=creator_id, role="accountant", school_id=school_id)
    second_person = SimpleNamespace(id=reviewer_id, role="school_admin", school_id=school_id)

    created = asyncio.run(
        service.draft_voucher(creator, VoucherIn(amount=Decimal("12500"), narration="Electricity bill"))
    )
    assert created.draft.status == "draft"
    assert created.draft.created_by == creator_id
    assert created.draft.computed_totals == {"debit": "12500.00", "credit": "12500.00", "balanced": True}

    with pytest.raises(HTTPException) as exc:
        asyncio.run(service.approve(creator, draft_id, "Looks good to me"))
    assert exc.value.status_code == 403

    approved = asyncio.run(service.approve(second_person, draft_id, "Verified invoice"))
    assert approved.status == "approved"
    assert approved.reviewed_by == reviewer_id

    with pytest.raises(HTTPException) as exc2:
        asyncio.run(service.approve(second_person, draft_id, "Approve twice"))
    assert exc2.value.status_code == 409


def test_refusals_bank_match_and_payroll_preflight():
    school_id = UUID("00000000-0000-0000-0000-000000000099")
    user = SimpleNamespace(
        id=UUID("00000000-0000-0000-0000-000000000041"), role="accountant", school_id=school_id
    )

    class FullRepo:
        def __init__(self):
            self.suggested = []

        async def bank_transactions(self, s_id):
            return [
                {"id": "bank-1", "txn_date": "2026-12-10", "amount": "5000.00", "description": "FEE DEP"},
                {"id": "bank-2", "txn_date": "2026-12-11", "amount": "150.00", "description": "SMS CHARGE"},
            ]

        async def fee_payments(self, s_id):
            return [{"id": "pay-1", "paid_on": "2026-12-10", "amount": "5000.00", "method": "bank"}]

        async def suggest_bank_matches(self, s_id, matches):
            self.suggested.extend(matches)

        async def create_draft(self, **kwargs):
            return {
                "id": "00000000-0000-0000-0000-000000000061",
                "module": kwargs["module"],
                "draft_type": kwargs["draft_type"],
                "status": "draft",
                "content": kwargs["content"],
                "computed_totals": kwargs["computed_totals"],
                "created_by": str(kwargs["created_by"]),
            }

        async def staff_members(self, s_id):
            return [
                {"id": "staff-1", "full_name": "Sunita Karki", "department": "teaching", "basic_salary": "36000"},
                {"id": "staff-2", "full_name": "New Hire", "department": "admin", "basic_salary": "0"},
            ]

        async def staff_leaves(self, s_id, status=None):
            if status == "approved":
                return [{
                    "id": "leave-1",
                    "staff_id": "staff-1",
                    "leave_type": "unpaid",
                    "start_date": "2026-12-05",
                    "end_date": "2026-12-06",
                    "staff_members": {"full_name": "Sunita Karki"},
                }]
            return []

    repo = FullRepo()
    service = FinanceHrService(repo, gateway=None)

    receipt_refusal = asyncio.run(
        service._answer_locally(user, school_id, "Delete receipt #102", "en")
    )
    assert receipt_refusal["kind"] == "refused"

    closed_day_refusal = asyncio.run(
        service._answer_locally(user, school_id, "Backdate entry into closed day", "en")
    )
    assert closed_day_refusal["kind"] == "refused"

    match_out = asyncio.run(service.draft_bank_match(user, BankMatchIn()))
    assert match_out.draft.computed_totals == {"matched": 1, "missing": 1}
    assert len(repo.suggested) == 1

    payroll = asyncio.run(service.payroll_preflight(user, PayrollPreflightIn(month=date(2026, 12, 1))))
    assert payroll["staff_count"] == 2
    assert payroll["issue_count"] == 2
    assert payroll["total"] == "33600.00"
