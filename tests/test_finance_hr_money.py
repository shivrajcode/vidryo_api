"""Week-1 style checks for Finance & HR money helpers (owner: Rojesh)."""

from datetime import date
from decimal import Decimal

from app.modules.finance_hr.money import days_overdue, money, overdue_bucket, rupee


def test_rupee_grouping():
    assert rupee(40500) == "Rs 40,500.00"
    assert rupee(Decimal("12500")) == "Rs 12,500.00"


def test_overdue_buckets():
    today = date(2026, 12, 15)
    assert overdue_bucket(date(2026, 12, 1), today) == "under_1m"
    assert overdue_bucket(date(2026, 10, 1), today) == "1_to_3m"
    assert overdue_bucket(date(2026, 8, 1), today) == "over_3m"
    assert overdue_bucket(date(2026, 12, 20), today) is None


def test_days_overdue_and_money_quantize():
    assert days_overdue(date(2026, 12, 1), date(2026, 12, 15)) == 14
    assert money("12.345") == Decimal("12.35")
    assert money(2.675) == Decimal("2.68")
