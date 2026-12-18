"""Seed Finance & HR demo rows for Rojesh's module (local only).

    python -m scripts.seed_finance_hr

Needs the main demo seed first (`python -m scripts.seed_demo`) so schools,
students and staff exist. Adds fee invoices, payments, bank lines and leaves.
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from datetime import date, timedelta

from app.core.config import get_settings
from app.core.supabase import init_supabase

NS = uuid.UUID("6f1d4a52-6a35-4f0e-9a43-2a7f1b0c9d11")


def sid(*parts: object) -> str:
    return str(uuid.uuid5(NS, ":".join(str(p) for p in parts)))


async def upsert(sb, table: str, rows: list[dict]) -> None:
    if not rows:
        return
    await sb.table(table).upsert(rows, on_conflict="id").execute()


async def main() -> None:
    settings = get_settings()
    if not settings.is_local:
        sys.exit("Refusing to seed: APP_ENV is not 'local'.")
    sb = await init_supabase()

    school_a = sid("school", "DEMO-A")
    today = date.today()

    # Students from the main seed (Grade 8 DEMO-A)
    grade8 = [
        "Aarav Shrestha", "Sita Rai", "Prabin Magar", "Anjali Thapa",
        "Roshan Bhandari", "Puja Khadka", "Nabin Gurung", "Srijana Basnet",
    ]
    invoices, payments = [], []
    # Over 3 months overdue
    for i, name in enumerate(grade8[:2]):
        iid = sid("fee_inv", "A", name, "old")
        invoices.append({
            "id": iid, "school_id": school_a, "student_id": sid("student", "A", name),
            "title": "Term fee — overdue", "amount": 22000 - i * 3500,
            "issued_on": (today - timedelta(days=140)).isoformat(),
            "due_date": (today - timedelta(days=120)).isoformat(),
            "status": "unpaid",
        })
    # 1–3 months
    for name in grade8[2:5]:
        invoices.append({
            "id": sid("fee_inv", "A", name, "mid"), "school_id": school_a,
            "student_id": sid("student", "A", name), "title": "Monthly fee",
            "amount": 8000, "issued_on": (today - timedelta(days=70)).isoformat(),
            "due_date": (today - timedelta(days=55)).isoformat(), "status": "unpaid",
        })
    # Partial payment example
    partial_id = sid("fee_inv", "A", grade8[5], "partial")
    invoices.append({
        "id": partial_id, "school_id": school_a, "student_id": sid("student", "A", grade8[5]),
        "title": "Transport fee", "amount": 5000,
        "issued_on": (today - timedelta(days=40)).isoformat(),
        "due_date": (today - timedelta(days=20)).isoformat(), "status": "partial",
    })
    payments.append({
        "id": sid("fee_pay", "A", grade8[5], "partial"), "school_id": school_a,
        "invoice_id": partial_id, "amount": 2000,
        "paid_on": (today - timedelta(days=10)).isoformat(), "method": "esewa",
        "reference": "ESEWA-DEMO-1",
    })
    # Matched bank/payment pair
    pay_match = {
        "id": sid("fee_pay", "A", "match", "1"), "school_id": school_a,
        "invoice_id": invoices[0]["id"], "amount": 5000,
        "paid_on": (today - timedelta(days=5)).isoformat(), "method": "bank",
        "reference": "NABIL-DEP-1",
    }
    # Keep invoice unpaid overall; this payment is only for bank matching demo rows
    # Use a tiny paid invoice instead for clean matching:
    tiny_inv = {
        "id": sid("fee_inv", "A", "bank", "tiny"), "school_id": school_a,
        "student_id": sid("student", "A", grade8[0]), "title": "Library fine",
        "amount": 5000, "issued_on": (today - timedelta(days=8)).isoformat(),
        "due_date": (today - timedelta(days=6)).isoformat(), "status": "paid",
    }
    invoices.append(tiny_inv)
    pay_match["invoice_id"] = tiny_inv["id"]
    payments.append(pay_match)

    await upsert(sb, "fee_invoices", invoices)
    await upsert(sb, "fee_payments", payments)

    bank = [
        {
            "id": sid("bank", "A", "1"), "school_id": school_a,
            "txn_date": pay_match["paid_on"], "amount": 5000,
            "description": "FEE COLLECTION SCH", "reference": "NABIL-DEP-1",
            "match_status": "unmatched",
        },
        {
            "id": sid("bank", "A", "2"), "school_id": school_a,
            "txn_date": (today - timedelta(days=3)).isoformat(), "amount": 150,
            "description": "NABIL SMS CHARGE", "reference": "SMS",
            "match_status": "unmatched",
        },
        {
            "id": sid("bank", "A", "3"), "school_id": school_a,
            "txn_date": (today - timedelta(days=2)).isoformat(), "amount": 12000,
            "description": "CASH DEP", "reference": "UNK",
            "match_status": "unmatched",
        },
    ]
    await upsert(sb, "bank_transactions", bank)

    # Leave for cover demo
    sunita = sid("staff", "A", "Sunita Karki")
    bikash = sid("staff", "A", "Bikash Thapa")
    start = today + timedelta(days=7)
    end = start + timedelta(days=2)
    leaves = [
        {
            "id": sid("leave", "A", "Sunita", "1"), "school_id": school_a,
            "staff_id": sunita, "start_date": start.isoformat(), "end_date": end.isoformat(),
            "leave_type": "casual", "status": "pending", "reason": "Family work",
        },
        {
            "id": sid("leave", "A", "Bikash", "1"), "school_id": school_a,
            "staff_id": bikash,
            "start_date": (today + timedelta(days=1)).isoformat(),
            "end_date": (today + timedelta(days=3)).isoformat(),
            "leave_type": "sick", "status": "approved", "reason": "Fever",
        },
    ]
    await upsert(sb, "staff_leaves", leaves)

    print(f"Finance/HR seed: {len(invoices)} invoices, {len(payments)} payments, "
          f"{len(bank)} bank lines, {len(leaves)} leaves for DEMO-A.")


if __name__ == "__main__":
    asyncio.run(main())
