"""Exact money helpers. AI never adds these numbers."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP


TWOPLACES = Decimal("0.01")


def money(value: Decimal | int | float | str) -> Decimal:
    d = value if isinstance(value, Decimal) else Decimal(str(value))
    return d.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def rupee(value: Decimal | int | float) -> str:
    n = money(value)
    sign = "-" if n < 0 else ""
    whole, _, frac = f"{abs(n):.2f}".partition(".")
    if len(whole) <= 3:
        grouped = whole
    else:
        tail, head = whole[-3:], whole[:-3]
        parts: list[str] = []
        while head:
            parts.append(head[-2:])
            head = head[:-2]
        parts.reverse()
        grouped = ",".join(parts) + "," + tail
    return f"Rs {sign}{grouped}.{frac}"


def overdue_bucket(due: date, today: date | None = None) -> str | None:
    today = today or date.today()
    if due >= today:
        return None
    days = (today - due).days
    if days <= 30:
        return "under_1m"
    if days <= 90:
        return "1_to_3m"
    return "over_3m"


def days_overdue(due: date, today: date | None = None) -> int:
    today = today or date.today()
    return max(0, (today - due).days)


def month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def add_days(d: date, n: int) -> date:
    return d + timedelta(days=n)
