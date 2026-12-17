"""
Deterministic Finance & HR tools.

The Gemini model only chooses which tool to call and writes the final wording.
All Rs totals, debit/credit checks, leave balances, and bank matches are done here.
"""

from __future__ import annotations

from . import mock_vidyro as vid
from .money import CLOSED_DAYS, TODAY, add_days, bs_str, rupee

ALLOWED = {
    "accountant": {
        "query_fee_defaulters",
        "get_financial_statements",
        "draft_fee_reminder_batch",
        "draft_journal_voucher",
        "suggest_bank_reco_matches",
        "audit_payroll_preflight",
    },
    "admin": {
        "query_fee_defaulters",
        "get_financial_statements",
        "draft_fee_reminder_batch",
        "draft_journal_voucher",
        "suggest_bank_reco_matches",
        "audit_payroll_preflight",
    },
    "principal": {
        "query_fee_defaulters",
        "get_financial_statements",
        "audit_payroll_preflight",
        "plan_leave_and_cover",
        "draft_monthly_payroll",
    },
    "hr": {
        "audit_payroll_preflight",
        "draft_monthly_payroll",
        "plan_leave_and_cover",
    },
    "teacher": set(),
}

APPROVE_ROLES = {
    "reminder": {"accountant", "admin", "principal"},
    "voucher": {"accountant", "admin", "principal"},
    "bank": {"accountant", "admin", "principal"},
    "leave": {"hr", "principal"},
    "payroll": {"principal"},
}

# Gemini function declarations (simple, intern-friendly schemas)
TOOL_DECLS = [
    {
        "name": "query_fee_defaulters",
        "description": "List students with unpaid fees by overdue bucket. Money totals are calculated in code.",
        "parameters": {
            "type": "object",
            "properties": {
                "bucket": {
                    "type": "string",
                    "enum": ["under_1m", "1_to_3m", "over_3m"],
                    "description": "Overdue bucket",
                },
                "class_id": {"type": "integer", "description": "Class number, e.g. 8"},
            },
            "required": ["bucket"],
        },
    },
    {
        "name": "get_financial_statements",
        "description": "Get income, expense and profit for a BS month, optionally compare with prior year.",
        "parameters": {
            "type": "object",
            "properties": {
                "bs_year": {"type": "integer"},
                "bs_month": {"type": "integer", "description": "1=Baisakh ... 8=Mangsir"},
                "compare_prior": {"type": "boolean"},
                "reply_lang": {"type": "string", "enum": ["en", "ne"]},
            },
            "required": ["bs_year", "bs_month"],
        },
    },
    {
        "name": "draft_fee_reminder_batch",
        "description": "Draft fee reminder messages. Does not send. Keeps {{student}} and {{amount}} chips.",
        "parameters": {
            "type": "object",
            "properties": {
                "bucket": {"type": "string", "enum": ["under_1m", "1_to_3m", "over_3m"]},
                "lang": {"type": "string", "enum": ["en", "ne", "rom"]},
            },
            "required": ["bucket", "lang"],
        },
    },
    {
        "name": "draft_journal_voucher",
        "description": "Draft a balanced payment/journal voucher. Does not post to the ledger.",
        "parameters": {
            "type": "object",
            "properties": {
                "voucher_type": {"type": "string", "enum": ["PV", "JV", "RV", "CV"]},
                "amount": {"type": "integer"},
                "debit_account": {"type": "string"},
                "credit_account": {"type": "string"},
                "bs_date": {"type": "string", "description": "YYYY-MM-DD BS date"},
                "narration": {"type": "string"},
            },
            "required": ["voucher_type", "amount", "debit_account", "credit_account"],
        },
    },
    {
        "name": "suggest_bank_reco_matches",
        "description": "Suggest matches between bank statement and cash book. Never locks the month.",
        "parameters": {
            "type": "object",
            "properties": {
                "bank_name": {"type": "string"},
            },
        },
    },
    {
        "name": "audit_payroll_preflight",
        "description": "Check attendance, salary setup and unpaid leave before preparing a payroll month.",
        "parameters": {
            "type": "object",
            "properties": {
                "bs_month_name": {"type": "string"},
            },
        },
    },
    {
        "name": "draft_monthly_payroll",
        "description": "Prepare a payroll draft only. Principal must approve before any GL posting.",
        "parameters": {
            "type": "object",
            "properties": {
                "bs_month_name": {"type": "string"},
            },
        },
    },
    {
        "name": "plan_leave_and_cover",
        "description": "Check leave balance and suggest class cover. Does not approve leave.",
        "parameters": {
            "type": "object",
            "properties": {
                "staff_name": {"type": "string"},
                "days": {"type": "integer"},
                "leave_type": {"type": "string", "enum": ["Casual", "Sick", "Annual", "Unpaid"]},
            },
            "required": ["staff_name", "days", "leave_type"],
        },
    },
    {
        "name": "refuse_blocked_action",
        "description": "Refuse unsafe actions like deleting receipts, reopening closed days, or auto-posting.",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
            },
            "required": ["reason"],
        },
    },
]


def role_may(role: str, tool_name: str) -> bool:
    if tool_name == "refuse_blocked_action":
        return True
    return tool_name in ALLOWED.get(role, set())


def run_tool(school_id: str, role: str, name: str, args: dict) -> dict:
    args = args or {}
    if not role_may(role, name):
        return {
            "ok": False,
            "blocked": True,
            "title": "Not allowed for this sign-in",
            "summary": "This role cannot use that Finance/HR tool. No pay or bank figure was returned.",
            "worked_out": ["Role gate blocked the tool.", "No sensitive data returned."],
            "draft": None,
        }

    if name == "query_fee_defaulters":
        return _fee_defaulters(school_id, args)
    if name == "get_financial_statements":
        return _statements(school_id, args)
    if name == "draft_fee_reminder_batch":
        return _reminder(school_id, args)
    if name == "draft_journal_voucher":
        return _voucher(args)
    if name == "suggest_bank_reco_matches":
        return _bank(school_id, args)
    if name == "audit_payroll_preflight":
        return _preflight(school_id, args)
    if name == "draft_monthly_payroll":
        return _payroll(school_id, args)
    if name == "plan_leave_and_cover":
        return _leave(school_id, args)
    if name == "refuse_blocked_action":
        return {
            "ok": False,
            "blocked": True,
            "title": "I can't do that",
            "summary": args.get("reason")
            or "A receipt cannot be deleted (cancel/reverse only). A closed day stays locked. AI cannot auto-post to the ledger.",
            "worked_out": ["Blocked by school rules.", "No receipt, date, or ledger change."],
            "draft": None,
        }
    return {
        "ok": False,
        "blocked": True,
        "title": "Unknown tool",
        "summary": f"Tool {name} is not available.",
        "worked_out": [],
        "draft": None,
    }


def _fee_defaulters(school_id, args):
    bucket = args.get("bucket") or "over_3m"
    grade = args.get("class_id")
    rows = []
    for student in vid.get_students(school_id):
        if student["bucket"] != bucket:
            continue
        if grade is not None and student["grade"] != int(grade):
            continue
        rows.append(student)
    total = sum(r["balance"] for r in rows)
    worked = [
        f"{r['name']} (Class {r['grade']}) — {r['months']} months — {rupee(r['balance'])}"
        for r in rows
    ]
    worked.append(f"Total {rupee(total)}")
    where = f"Class {grade}, " if grade is not None else ""
    return {
        "ok": True,
        "blocked": False,
        "title": "Students with fee still unpaid",
        "summary": f"Found {len(rows)} students ({where}bucket {bucket}). Together they owe {rupee(total)}.",
        "worked_out": worked,
        "draft": None,
        "data": {"count": len(rows), "total": total, "rows": rows},
    }


def _statements(school_id, args):
    year = int(args.get("bs_year") or 2083)
    month = int(args.get("bs_month") or 8)
    now = vid.statement_for_month(school_id, year, month)
    prior = vid.statement_for_month(school_id, year - 1, month) if args.get("compare_prior", True) else None
    worked = [
        f"Income {rupee(now['income'])}",
        f"Spending {rupee(now['expense'])}",
        f"Left over {rupee(now['profit'])}",
    ]
    if prior:
        diff = now["profit"] - prior["profit"]
        worked.append(f"Same month last year left over {rupee(prior['profit'])}")
        worked.append(f"Difference {rupee(diff)}")
        if args.get("reply_lang") == "ne":
            word = "बढी" if diff >= 0 else "कम"
            summary = (
                f"मंसिर {year} को आय रु {now['income']:,}, खर्च रु {now['expense']:,}, "
                f"नाफा रु {now['profit']:,}। गत वर्ष नाफा रु {prior['profit']:,}। "
                f"नाफा रु {abs(diff):,} ले {word} छ।"
            ).replace(",", "")
            # Use Nepali grouping via rupee helper text instead:
            summary = (
                f"यो महिनाको आय {rupee(now['income'])}, खर्च {rupee(now['expense'])}, "
                f"नाफा {rupee(now['profit'])}। गत वर्षको नाफा {rupee(prior['profit'])}। "
                f"अन्तर {rupee(diff)} ({word})."
            )
        else:
            summary = (
                f"This month income {rupee(now['income'])}, spending {rupee(now['expense'])}, "
                f"left over {rupee(now['profit'])}. Last year left over {rupee(prior['profit'])}. "
                f"Difference {rupee(diff)}."
            )
    else:
        summary = (
            f"Income {rupee(now['income'])}, spending {rupee(now['expense'])}, "
            f"left over {rupee(now['profit'])}."
        )
    return {
        "ok": True,
        "blocked": False,
        "title": "Profit and spending",
        "summary": summary,
        "worked_out": worked,
        "draft": None,
        "data": {"now": now, "prior": prior},
    }


def _reminder(school_id, args):
    bucket = args.get("bucket") or "1_to_3m"
    lang = args.get("lang") or "en"
    include, skipped = [], []
    for student in vid.get_students(school_id):
        if student["bucket"] != bucket:
            continue
        if student["promise"]:
            skipped.append(student["name"])
            continue
        include.append({"id": student["id"], "name": student["name"], "amount": student["balance"]})
    if lang == "ne":
        template = (
            "आदरणीय अभिभावकज्यू,\n"
            "{{student}} को शुल्क {{amount}} बाँकी छ। कृपया चाँडै विद्यालयमा बुझाइदिनुहोस्।\n"
            "— लेखा शाखा"
        )
        title = "शुल्क रिमाइन्डर ड्राफ्ट"
        summary = (
            f"{len(include)} अभिभावकका लागि नेपाली रिमाइन्डर ड्राफ्ट तयार छ। "
            "{{student}} र {{amount}} यथावत् छ। पठाइएको छैन।"
        )
    else:
        template = (
            "Dear parent, {{student}} still has a fee balance of {{amount}}. "
            "Please pay the school when you can. — Accounts"
        )
        title = "Fee reminder draft"
        summary = f"Drafted {len(include)} reminders. Chips kept. Not sent."
    worked = [f"{r['name']} — {rupee(r['amount'])}" for r in include]
    worked += [f"Left out (promise to pay): {n}" for n in skipped]
    draft = {
        "type": "reminder",
        "lang": lang,
        "bucket": bucket,
        "template": template,
        "recipients": include,
        "skipped_promise": skipped,
        "sent": False,
    }
    return {
        "ok": True,
        "blocked": False,
        "title": title,
        "summary": summary,
        "worked_out": worked,
        "draft": draft,
    }


def _voucher(args):
    amount = int(args.get("amount") or 0)
    day = args.get("bs_date") or bs_str(*TODAY)
    debit = args.get("debit_account") or "Utilities"
    credit = args.get("credit_account") or "eSewa"
    vtype = args.get("voucher_type") or "PV"
    if day in CLOSED_DAYS:
        return {
            "ok": False,
            "blocked": True,
            "title": "That date is closed",
            "summary": f"Day {day} is locked by daily closing. No voucher draft was created.",
            "worked_out": ["Closed-day rule blocked the draft."],
            "draft": None,
        }
    if amount <= 0:
        return {
            "ok": False,
            "blocked": True,
            "title": "Need a valid amount",
            "summary": "Amount must be greater than zero.",
            "worked_out": [],
            "draft": None,
        }
    lines = [
        {"account": debit, "dr": amount, "cr": 0},
        {"account": credit, "dr": 0, "cr": amount},
    ]
    if sum(l["dr"] for l in lines) != sum(l["cr"] for l in lines):
        return {
            "ok": False,
            "blocked": True,
            "title": "Debit and credit do not match",
            "summary": "Invariant check failed. Draft refused.",
            "worked_out": [],
            "draft": None,
        }
    draft = {
        "type": "voucher",
        "voucher_type": vtype,
        "date": day,
        "lines": lines,
        "dr": amount,
        "cr": amount,
        "narration": args.get("narration") or "",
        "posted": False,
    }
    return {
        "ok": True,
        "blocked": False,
        "title": "Payment voucher draft",
        "summary": (
            f"Prepared a {vtype} for {rupee(amount)} ({debit} / {credit}) on {day}. "
            "Debit equals credit. Waiting for a person. Not in the account book."
        ),
        "worked_out": [
            f"Debit {debit} {rupee(amount)}",
            f"Credit {credit} {rupee(amount)}",
            "Debit and credit match.",
            f"Date {day} is open.",
            "Saved as draft only.",
        ],
        "draft": draft,
    }


def _bank(school_id, args):
    gl, bank = vid.get_bank_and_gl(school_id)
    used = set()
    matches = []
    for line in bank:
        hit = None
        for g in gl:
            if g["id"] in used:
                continue
            if g["amount"] == line["amount"] and g["direction"] == line["direction"] and g["date"] == line["date"]:
                hit = g
                break
        if hit:
            used.add(hit["id"])
            matches.append({
                "bank_id": line["id"],
                "gl_id": hit["id"],
                "amount": line["amount"],
                "confidence": 0.98,
                "why": "Same amount, direction, and day",
            })
    missing = []
    for line in bank:
        if any(m["bank_id"] == line["id"] for m in matches):
            continue
        if "CHARGE" in line["note"] or line["amount"] == 150:
            missing.append({
                "amount": line["amount"],
                "confidence": 0.9,
                "suggestion": f"Draft voucher: debit Bank charges {rupee(line['amount'])}, credit Nabil {rupee(line['amount'])}.",
            })
        else:
            missing.append({
                "amount": line["amount"],
                "confidence": 0.4,
                "suggestion": f"Unidentified bank line {rupee(line['amount'])}. A person should name it.",
            })
    outstanding = [g for g in gl if g["id"] not in used]
    draft = {
        "type": "bank",
        "bank_name": args.get("bank_name") or "Nabil",
        "matches": matches,
        "missing": missing,
        "outstanding": [{"id": g["id"], "amount": g["amount"], "note": g["note"]} for g in outstanding],
        "month_locked": False,
    }
    worked = [f"Matched {m['gl_id']} ↔ {m['bank_id']} · {rupee(m['amount'])}" for m in matches]
    worked += [m["suggestion"] for m in missing]
    worked += [f"In books, not on statement: {g['note']} {rupee(g['amount'])}" for g in outstanding]
    worked.append("Month was not locked.")
    return {
        "ok": True,
        "blocked": False,
        "title": "Bank match suggestions",
        "summary": (
            f"{len(matches)} matches, {len(missing)} bank lines need attention, "
            f"{len(outstanding)} book lines not on the statement. Suggestions only."
        ),
        "worked_out": worked,
        "draft": draft,
    }


def _preflight(school_id, args):
    month = args.get("bs_month_name") or "Mangsir"
    staff = vid.get_staff(school_id)
    unmarked = [p for p in staff if not p["marked"]]
    missing = [p for p in staff if p["salary"] is None]
    unpaid = [p for p in staff if p["unpaid_days"] > 0]
    worked = []
    for p in unmarked:
        worked.append(f"{p['name']} — attendance not marked (would count Absent).")
    for p in missing:
        worked.append(f"{p['name']} — no monthly pay figure on file.")
    for p in unpaid:
        cut = (p["salary"] // 30) * p["unpaid_days"]
        worked.append(
            f"{p['name']} — {p['unpaid_days']} unpaid leave days → reduce by {rupee(cut)} "
            f"({rupee(p['salary'])} ÷ 30 × {p['unpaid_days']})."
        )
    return {
        "ok": True,
        "blocked": False,
        "title": "Check before preparing pay",
        "summary": (
            f"Checked before {month} pay. {len(unmarked)} unmarked, "
            f"{len(missing)} missing pay setup, {len(unpaid)} unpaid leave. Nothing saved to payroll."
        ),
        "worked_out": worked,
        "draft": None,
    }


def _payroll(school_id, args):
    month = args.get("bs_month_name") or "Mangsir 2083"
    ready, blocked = [], []
    for person in vid.get_staff(school_id):
        if person["salary"] is None or not person["marked"]:
            reason = "no pay figure" if person["salary"] is None else "attendance not marked"
            blocked.append(f"{person['name']} — {reason}")
            continue
        amount = vid.payable(person)
        ready.append({"name": person["name"], "amount": amount})
    total = sum(r["amount"] for r in ready)
    draft = {
        "type": "payroll",
        "month": month,
        "lines": ready,
        "total": total,
        "blocked": blocked,
        "posted": False,
    }
    worked = [f"{r['name']} — {rupee(r['amount'])}" for r in ready]
    worked.append(f"Draft total {rupee(total)}")
    worked += [f"Held back: {b}" for b in blocked]
    worked.append("Not posted to General Ledger.")
    return {
        "ok": True,
        "blocked": False,
        "title": "Payroll draft",
        "summary": (
            f"{month} pay drafted. Total {rupee(total)}. "
            "Principal must agree before anyone posts it to the ledger."
        ),
        "worked_out": worked,
        "draft": draft,
    }


def _leave(school_id, args):
    name = (args.get("staff_name") or "Ram").lower()
    days_n = int(args.get("days") or 3)
    leave_type = args.get("leave_type") or "Casual"
    staff = vid.get_staff(school_id)
    person = next(
        (p for p in staff if name in p["name"].lower() or name in p["called"].lower()),
        None,
    )
    if not person:
        return {
            "ok": False,
            "blocked": True,
            "title": "Staff not found",
            "summary": f"Could not find staff matching '{args.get('staff_name')}'.",
            "worked_out": [],
            "draft": None,
        }
    days = [add_days(*TODAY, 7 + i) for i in range(days_n)]
    remaining = person["casual_total"] - person["casual_used"]
    after = remaining - days_n
    window = {add_days(*TODAY, i) for i in range(14)}
    already = []
    for p in staff:
        if p["id"] == person["id"]:
            continue
        if any(d in window for d in p["away"]):
            already.append(p["name"])
    free = []
    for p in staff:
        if p["id"] == person["id"] or p["job"] != "teacher":
            continue
        if not p["marked"]:
            continue
        if any(d in set(days) for d in p["away"]):
            continue
        score = 2 if p["subject"] == person["subject"] else 1
        free.append((score, p))
    free.sort(key=lambda x: (-x[0], x[1]["name"]))
    cover = [p["name"] for _, p in free]
    draft = {
        "type": "leave",
        "staff_id": person["id"],
        "staff_name": person["name"],
        "leave_type": leave_type,
        "days": [bs_str(*d) for d in days],
        "casual_total": person["casual_total"],
        "remaining_before": remaining,
        "remaining_after": after,
        "already_away": already,
        "cover": cover,
        "leave_status_changed": False,
    }
    worked = [
        f"{leave_type} allowance {person['casual_total']}, used {person['casual_used']}, left {remaining}.",
        f"Request {days_n} days → {after} would remain.",
        f"Next 14 days already away ({len(already)}): {', '.join(already) or 'none'}.",
        "Warning at 2 away, stronger at 3+.",
        "Cover (best first): " + "; ".join(cover),
    ]
    return {
        "ok": True,
        "blocked": False,
        "title": "Leave cover suggestion",
        "summary": (
            f"{person['called']} can request {days_n} {leave_type} days "
            f"({remaining} left before, {after} after). "
            f"Best cover: {cover[0] if cover else 'none found'}. Leave is not approved yet."
        ),
        "worked_out": worked,
        "draft": draft,
    }
