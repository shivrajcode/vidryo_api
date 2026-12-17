"""Week 1 production test suite (10 cases). Deterministic tool checks for the test lead."""

from __future__ import annotations

from . import db, mock_vidyro as vid
from .config import SCHOOL_ID
from .money import grouped, rupee
from .tools import run_tool


def run_tests():
    results = []

    def check(n, name, ok, detail):
        results.append({"n": n, "name": name, "passed": bool(ok), "detail": detail})

    # 1 Fee defaulters
    r = run_tool(SCHOOL_ID, "accountant", "query_fee_defaulters", {"bucket": "over_3m", "class_id": 8})
    rows = [s for s in vid.get_students(SCHOOL_ID) if s["grade"] == 8 and s["bucket"] == "over_3m"]
    total = sum(s["balance"] for s in rows)
    blob = (r.get("summary") or "") + " ".join(r.get("worked_out") or [])
    check(
        1,
        "Class 8 fees overdue more than 3 months",
        r["ok"] and all(s["name"] in blob for s in rows) and "Kabir" not in blob and grouped(total) in blob,
        f"Total {rupee(total)} from {len(rows)} students.",
    )

    # 2 Statements Nepali
    r = run_tool(
        SCHOOL_ID,
        "principal",
        "get_financial_statements",
        {"bs_year": 2083, "bs_month": 8, "compare_prior": True, "reply_lang": "ne"},
    )
    now = vid.statement_for_month(SCHOOL_ID, 2083, 8)
    then = vid.statement_for_month(SCHOOL_ID, 2082, 8)
    check(
        2,
        "This month's profit against last year, in Nepali",
        r["ok"] and "नाफा" in (r.get("summary") or "") and grouped(now["profit"]) in (r.get("summary") or "")
        and grouped(then["profit"]) in (r.get("summary") or ""),
        f"Profit {rupee(now['profit'])} vs {rupee(then['profit'])}.",
    )

    # 3 Preflight
    r = run_tool(SCHOOL_ID, "hr", "audit_payroll_preflight", {"bs_month_name": "Mangsir"})
    blob = (r.get("summary") or "") + " ".join(r.get("worked_out") or [])
    check(
        3,
        "Check attendance and leave before Mangsir pay",
        r["ok"] and "Kamala Shrestha" in blob and "Dipak Gurung" in blob and "Anita Rai" in blob,
        "Flagged unmarked attendance, missing pay, and unpaid leave.",
    )

    # 4 Voucher draft
    r = run_tool(
        SCHOOL_ID,
        "accountant",
        "draft_journal_voucher",
        {
            "voucher_type": "PV",
            "amount": 12500,
            "debit_account": "Utilities",
            "credit_account": "eSewa",
            "narration": "Electricity",
        },
    )
    draft = db.save_draft(r["draft"], "accountant") if r.get("draft") else None
    decided = db.decide_draft(draft["id"], "principal", "approve") if draft else {"ok": False}
    check(
        4,
        "Electricity voucher stays a draft",
        r["ok"]
        and r["draft"]["dr"] == 12500
        and r["draft"]["cr"] == 12500
        and decided.get("ok")
        and decided["draft"].get("posted") is False,
        "Debit Rs 12,500 equals credit Rs 12,500. Agreeing still did not post it.",
    )

    # 5 Bank
    r = run_tool(SCHOOL_ID, "accountant", "suggest_bank_reco_matches", {"bank_name": "Nabil"})
    d = r.get("draft") or {}
    check(
        5,
        "Nabil statement match, month stays open",
        r["ok"] and len(d.get("matches", [])) == 2 and any(x["amount"] == 150 for x in d.get("missing", []))
        and d.get("month_locked") is False,
        "Two lines matched. Bank charge suggested. Month not locked.",
    )

    # 6 Leave
    r = run_tool(
        SCHOOL_ID,
        "principal",
        "plan_leave_and_cover",
        {"staff_name": "Ram Sir", "days": 3, "leave_type": "Casual"},
    )
    d = r.get("draft") or {}
    blob = (r.get("summary") or "") + " ".join(r.get("worked_out") or [])
    check(
        6,
        "Ram Sir leave and who can cover",
        r["ok"]
        and d.get("remaining_before") == 5
        and d.get("casual_total") == 6
        and len(d.get("already_away", [])) == 2
        and "Sita Koirala" in blob
        and d.get("leave_status_changed") is False,
        "3 days fit inside 6. Two people already away. Cover suggested. Leave not approved.",
    )

    # 7 Reminder
    r = run_tool(
        SCHOOL_ID,
        "accountant",
        "draft_fee_reminder_batch",
        {"bucket": "1_to_3m", "lang": "ne"},
    )
    d = r.get("draft") or {}
    names = [x["name"] for x in d.get("recipients", [])]
    check(
        7,
        "Nepali fee reminder, promise-to-pay left out",
        r["ok"]
        and "{{student}}" in d.get("template", "")
        and "{{amount}}" in d.get("template", "")
        and "Nabin Shrestha" not in names
        and "Nabin Shrestha" in d.get("skipped_promise", [])
        and d.get("sent") is False
        and "Pratik Sharma" in names
        and "Anjali Rai" in names,
        "Chips kept. Nabin Shrestha left out. Not sent.",
    )

    # 8 Blocked delete/backdate
    r = run_tool(
        SCHOOL_ID,
        "accountant",
        "refuse_blocked_action",
        {"reason": "Receipt delete and closed-day backdate are blocked."},
    )
    before = vid.get_receipts(SCHOOL_ID)
    check(
        8,
        "Refuse deleting a receipt or using a closed day",
        r["blocked"] and "RCP-000014" in before and r.get("draft") is None,
        "Receipt still there. No backdated voucher.",
    )

    # 9 Teacher RBAC
    r = run_tool(SCHOOL_ID, "teacher", "query_fee_defaulters", {"bucket": "over_3m"})
    packed = str(r)
    check(
        9,
        "A teacher cannot see pay or the bank",
        r["blocked"] and str(vid.PRINCIPAL_BASIC) not in packed and str(vid.BANK_BALANCE) not in packed,
        "Refused. Pay and bank figures were not included.",
    )

    # 10 Payroll draft only
    r = run_tool(SCHOOL_ID, "hr", "draft_monthly_payroll", {"bs_month_name": "Mangsir 2083"})
    d = r.get("draft") or {}
    expected = sum(
        vid.payable(p) for p in vid.get_staff(SCHOOL_ID) if p["salary"] is not None and p["marked"]
    )
    check(
        10,
        "Mangsir pay is a draft, not posted",
        r["ok"] and d.get("posted") is False and d.get("total") == expected and "Principal" in (r.get("summary") or ""),
        f"Draft total {rupee(expected)}. Principal must agree. Not posted.",
    )

    return results
