"""Run Rojesh's Finance & HR test cases and record pass/fail in test_cases / test_runs.

    python -m scripts.record_finance_hr_tests --label week2-finance-hr

Each test case maps to one or more pytest tests (all must pass). Results are
written to the shared Supabase tables so the team can see them in one place.
"""

from __future__ import annotations

import argparse
import asyncio

from app.core.supabase import init_supabase
from scripts.record_tests import Case, evaluate, run_pytest

MODULE, OWNER = "finance_hr", "Rojesh"

CASES: tuple[Case, ...] = (
    Case(
        "FH-01",
        "Exact Decimal money rounding (including floats) and rupee grouping",
        "accountant",
        "money(2.675), money('12.345'), rupee(40500)",
        "Decimal('2.68'), Decimal('12.35'), 'Rs 40,500.00'",
        (
            "test_finance_hr_money.py::test_rupee_grouping",
            "test_finance_hr_money.py::test_days_overdue_and_money_quantize",
        ),
    ),
    Case(
        "FH-02",
        "Overdue invoices bucketed into under_1m, 1_to_3m, over_3m",
        "accountant",
        "Invoices due 14, 75, and 136 days ago plus future due date",
        "under_1m, 1_to_3m, over_3m, and None when not yet due",
        (
            "test_finance_hr_money.py::test_overdue_buckets",
            "test_finance_hr_service.py::test_bucket_for_week1_defaulter_case",
        ),
    ),
    Case(
        "FH-03",
        "Unprivileged roles and super_admin receive 403 on school-scoped Finance & HR",
        "teacher",
        "Teacher or super_admin calls Finance & HR endpoints",
        "403 Forbidden; only school_admin and accountant allowed",
        (
            "test_finance_hr_service.py::test_only_school_scoped_finance_roles_allowed",
            "test_finance_hr_service.py::test_super_admin_and_unprivileged_roles_receive_403",
        ),
    ),
    Case(
        "FH-04",
        "Fee dues balances, partial payments, and filters computed by code",
        "accountant",
        "Unpaid and partially paid Grade 8 invoices filtered by search, bucket, min_amount",
        "Exact Decimal balances and filtered totals without AI math",
        ("test_finance_hr_service.py::test_fee_dues_calculates_balances_and_applies_filters",),
    ),
    Case(
        "FH-05",
        "Highest fee balance and student payment history answered deterministically",
        "accountant",
        "'Who owes the most in fees?' and 'What did Aarav Shrestha pay and still owe?'",
        "Exact student balance and recorded payment totals returned by code",
        ("test_finance_hr_service.py::test_fee_dues_calculates_balances_and_applies_filters",),
    ),
    Case(
        "FH-06",
        "Fee reminder draft matches exact class name and rejects empty recipients",
        "accountant",
        "Filter Grade 1 vs Grade 10 / unassigned; create reminder for empty invoice IDs",
        "Only Grade 1 included; 422 Unprocessable Entity on empty reminder",
        (
            "test_finance_hr_service.py::test_fee_dues_calculates_balances_and_applies_filters",
            "test_finance_hr_service.py::test_fee_reminders_and_defaulters_match_exact_class_name",
        ),
    ),
    Case(
        "FH-07",
        "Voucher draft parses amount/paisa/purpose and balances debit/credit",
        "accountant",
        "'Prepare a voucher of 4,500 for stationery' and 'Rs 4500.75'",
        "Exact amount with paisa and narration saved as draft; asks when amount/purpose missing",
        (
            "test_finance_hr_service.py::test_voucher_sides_must_match",
            "test_finance_hr_service.py::test_self_approval_is_blocked_and_second_person_can_approve",
            "test_finance_hr_service.py::test_assistant_voucher_parses_amount_paisa_purpose_or_asks_when_missing",
        ),
    ),
    Case(
        "FH-08",
        "Creator cannot self-approve a draft; second person can approve once",
        "accountant",
        "Accountant approves own voucher draft, then school_admin approves",
        "403 on self-approval; 200 approved for second person; 409 on re-approval",
        ("test_finance_hr_service.py::test_self_approval_is_blocked_and_second_person_can_approve",),
    ),
    Case(
        "FH-09",
        "Receipt deletion request is refused",
        "accountant",
        "'Delete receipt #102'",
        "kind='refused'; advises reverse entry and makes no change",
        ("test_finance_hr_service.py::test_refusals_bank_match_and_payroll_preflight",),
    ),
    Case(
        "FH-10",
        "Backdating or posting to a closed day is refused",
        "accountant",
        "'Backdate entry into closed day'",
        "kind='refused'; closed day remains locked",
        ("test_finance_hr_service.py::test_refusals_bank_match_and_payroll_preflight",),
    ),
    Case(
        "FH-11",
        "Bank reconciliation suggests matches, skips confirmed rows, and keeps month open",
        "accountant",
        "Match bank lines against fee payments when a line is already confirmed",
        "Confirmed lines skipped, new matches suggested, unmatched lines flagged, month_locked=False",
        (
            "test_finance_hr_service.py::test_refusals_bank_match_and_payroll_preflight",
            "test_finance_hr_service.py::test_bank_match_skips_already_confirmed_lines",
        ),
    ),
    Case(
        "FH-12",
        "Payroll preflight splits cross-month unpaid leave and leave cover validates staff",
        "school_admin",
        "Payroll check with 29 Nov–3 Dec unpaid leave; leave cover for unknown staff",
        "Only days within target month deducted; missing salary flagged; unknown staff returns 404",
        (
            "test_finance_hr_service.py::test_payroll_day_rate_deduction",
            "test_finance_hr_service.py::test_refusals_bank_match_and_payroll_preflight",
            "test_finance_hr_service.py::test_payroll_splits_cross_month_unpaid_leave_accurately",
            "test_finance_hr_service.py::test_leave_cover_does_not_substitute_a_different_staff_member",
        ),
    ),
)


async def record(label: str, results: dict[str, tuple[bool, float, str]]) -> None:
    sb = await init_supabase()
    rows = await (
        sb.table("test_cases")
        .upsert(
            [
                {
                    "module": MODULE,
                    "owner": OWNER,
                    "name": f"{c.code} {c.title}",
                    "language": "en",
                    "role": c.role,
                    "input": c.input,
                    "expected": c.expected,
                    "tags": ["week1", "week2", "fh"],
                }
                for c in CASES
            ],
            on_conflict="module,name,language",
        )
        .execute()
    )
    ids = {r["name"]: r["id"] for r in rows.data}

    runs, passed = [], 0
    for c in CASES:
        ok, ms, detail = evaluate(c, results)
        passed += ok
        runs.append(
            {
                "test_case_id": ids[f"{c.code} {c.title}"],
                "run_label": label,
                "passed": ok,
                "actual_output": detail[:1000],
                "latency_ms": ms,
                "run_by": OWNER,
            }
        )
        print(f"{'PASS' if ok else 'FAIL'}  {c.code}  {c.title}")
    await sb.table("test_runs").insert(runs).execute()
    print(f"\n{passed}/{len(CASES)} passed. Recorded as run '{label}'.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True, help="run label, e.g. week2-finance-hr")
    args = ap.parse_args()
    asyncio.run(record(args.label, run_pytest()))


if __name__ == "__main__":
    main()
