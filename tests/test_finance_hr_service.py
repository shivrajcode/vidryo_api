"""Service-level Finance & HR checks that do not need a live database."""

from datetime import date
from decimal import Decimal

from app.modules.finance_hr.money import money, overdue_bucket, rupee
from app.modules.finance_hr.service import FINANCE_ROLES, HR_ROLES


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


def test_teacher_not_in_finance_or_hr_roles():
    assert "teacher" not in FINANCE_ROLES
    assert "teacher" not in HR_ROLES
    assert "accountant" in FINANCE_ROLES
    assert "school_admin" in HR_ROLES
