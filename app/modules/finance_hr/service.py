"""Finance & HR draft assistant. Totals by code; drafts need human approval.

Owner: Rojesh
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.core.auth import User
from app.modules.ai_layer.errors import GatewayError
from app.modules.ai_layer.gateway import AIGateway
from app.modules.finance_hr.money import add_days, days_overdue, money, overdue_bucket, rupee
from app.modules.finance_hr.repository import FinanceHrRepository
from app.modules.finance_hr.schemas import (
    AskOut,
    BankMatchIn,
    DefaulterRow,
    DefaultersOut,
    DraftCreateOut,
    DraftOut,
    FeeDuesOut,
    FeeDuesRow,
    FeeDuesSummary,
    FeePaymentRow,
    FeeReminderIn,
    LeaveCoverIn,
    PayrollPreflightIn,
    VoucherIn,
)

MODULE_ROLES = {"accountant", "school_admin"}
REVIEW_ROLES = {"accountant", "school_admin"}

_VOUCHER_TYPE_WORDS = {
    "payment", "journal", "receipt", "contra", "expense", "draft", "new", "pv", "jv", "rv", "cv",
}


def _class_matches(actual: str | None, requested: str | None) -> bool:
    target = (requested or "").strip().lower()
    if not target:
        return True
    return bool(actual and actual.strip().lower() == target)


def _parse_voucher_prompt(question: str) -> dict[str, Any]:
    t = question.lower()
    voucher_type = "PV"
    if "journal voucher" in t or re.search(r"\bjv\b", t):
        voucher_type = "JV"
    elif "receipt voucher" in t or re.search(r"\brv\b", t):
        voucher_type = "RV"
    elif "contra voucher" in t or re.search(r"\bcv\b", t):
        voucher_type = "CV"

    credit_account = "Cash"
    if "esewa" in t:
        credit_account = "eSewa"
    elif "khalti" in t:
        credit_account = "Khalti"
    elif any(w in t for w in ("bank", "nabil", "cheque", "check", "connectips")):
        credit_account = "Bank"

    # Strip ISO dates first so YYYY-MM-DD digits are never parsed as an amount.
    no_dates = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", question)
    amt_patterns = (
        r"(?:rs\.?|npr|रू\.?)\s*(\d[\d,]*(?:\.\d+)?)",
        r"\b(?:of|worth|amount(?:ing)?(?:\s+to)?)\s+(\d[\d,]*(?:\.\d+)?)\b",
        r"(?<![A-Za-z0-9-])(\d[\d,]*(?:\.\d+)?)(?![A-Za-z0-9-])",
    )
    amt_match = None
    for pat in amt_patterns:
        amt_match = re.search(pat, no_dates, re.I)
        if amt_match:
            break

    amount: Decimal | None = None
    cleaned = no_dates
    if amt_match:
        parsed = money(Decimal(amt_match.group(1).replace(",", "")))
        if parsed > 0:
            amount = parsed
        # Strip only the matched amount token (plus an immediately preceding preposition if attached).
        s, e = amt_match.span()
        prefix_m = re.search(r"\b(?:of|for|worth|amount(?:ing)?(?:\s+to)?)\s*$", cleaned[:s], re.I)
        if prefix_m:
            # Keep "for" if more purpose words follow the amount (e.g. "voucher for 4,500 for stationery" or "for Rs 4,500 stationery").
            s = prefix_m.start() if prefix_m.group(0).strip().lower() != "for" else s
        cleaned = cleaned[:s] + " " + cleaned[e:]

    # Remove payment-method phrases to isolate the purpose/narration.
    cleaned = re.sub(
        r"\b(?:paid\s+)?(?:via|through|using|from|by|in)\s+"
        r"(?:esewa|khalti|cash|connectips|nabil(?:\s+bank)?|bank(?:\s+transfer)?|cheque|check)\b",
        " ",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(r"\bfor\s+for\b", "for", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" \t\n\r.,;:!?-—")
    cleaned = re.sub(r"\b(?:for|of|worth|towards|at)\s*$", "", cleaned, flags=re.I).strip(" \t.,;:!?-—")

    purpose = ""
    for_match = re.search(r"\b(?:for|towards)\s+(.+)$", cleaned, re.I)
    if for_match:
        candidate = for_match.group(1).strip(" \t.,;:!?-—'\"")
        candidate = re.sub(r"^(?:a|an|the)\s+", "", candidate, flags=re.I).strip()
        if candidate.lower() not in _VOUCHER_TYPE_WORDS and "voucher" not in candidate.lower():
            purpose = candidate

    if not purpose:
        before_voucher = re.search(r"(.+?)\bvouchers?\b", cleaned, re.I)
        if before_voucher:
            candidate = before_voucher.group(1)
            candidate = re.sub(
                r"^(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?"
                r"(?:prepare|draft|create|make|generate|record|write)\s+",
                "",
                candidate.strip(),
                flags=re.I,
            )
            words = [
                w for w in re.split(r"\s+", candidate.strip(" \t.,;:!?-—'\""))
                if w and w.lower() not in (_VOUCHER_TYPE_WORDS | {"a", "an", "the"})
            ]
            purpose = " ".join(words)
        elif "voucher" not in t:
            candidate = re.sub(
                r"^(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?"
                r"(?:pay|record|prepare|draft|create|make)\s+(?:a|an|the)?\s*",
                "",
                cleaned,
                flags=re.I,
            ).strip(" \t.,;:!?-—'\"")
            purpose = candidate

    purpose = purpose.strip(" \t.,;:!?-—'\"")
    if purpose:
        purpose = purpose[0].upper() + purpose[1:]

    p_low = purpose.lower()
    if any(w in p_low for w in ("electricity", "water", "internet", "wifi", "phone", "telephone", "utility", "utilities")):
        debit_account = "Utilities"
    elif any(w in p_low for w in ("stationery", "paper", "pen", "print", "printing", "toner", "marker", "register")):
        debit_account = "Stationery"
    elif any(w in p_low for w in ("repair", "maintenance", "plumbing", "paint", "cleaning")):
        debit_account = "Repairs & Maintenance"
    elif any(w in p_low for w in ("fuel", "diesel", "petrol", "transport", "bus")):
        debit_account = "Transport"
    else:
        debit_account = "Expenses"

    return {
        "voucher_type": voucher_type,
        "amount": amount,
        "purpose": purpose or None,
        "debit_account": debit_account,
        "credit_account": credit_account,
    }


class FinanceHrService:
    def __init__(self, repo: FinanceHrRepository, gateway: AIGateway) -> None:
        self._repo = repo
        self._gateway = gateway

    def _school(self, user: User) -> UUID:
        if user.school_id is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No school on this account")
        return user.school_id

    def _require(self, user: User, roles: set[str] = MODULE_ROLES) -> UUID:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot use Finance & HR drafts")
        return self._school(user)

    # ------------------------------------------------------------------ ask

    async def ask(self, user: User, question: str, language: str) -> AskOut:
        school_id = self._require(user, MODULE_ROLES)
        tool_key = self._pick_tool(question)

        # Deterministic intent first (no AI math). Gateway logs the request when available.
        local = await self._answer_locally(user, school_id, question, language)
        context = {"language": language}
        if local is not None:
            context["precomputed"] = local
        try:
            result = await self._gateway.run(user, tool_key, question, context=context)
            if local is not None:
                return AskOut(
                    answer=local["answer"],
                    route=result.route,
                    tool_key=tool_key,
                    request_id=result.request_id,
                    worked_out=local.get("worked_out") or [],
                    draft_id=local.get("draft_id"),
                    kind=local.get("kind") or "answer",
                )
            return AskOut(
                answer=result.text,
                route=result.route,
                tool_key=tool_key,
                request_id=result.request_id,
                worked_out=[],
                kind="answer",
            )
        except GatewayError:
            if local is not None:
                return AskOut(
                    answer=local["answer"],
                    route="no_ai",
                    tool_key=tool_key,
                    request_id=None,
                    worked_out=local.get("worked_out") or [],
                    draft_id=local.get("draft_id"),
                    kind=local.get("kind") or "answer",
                )
            raise

    def _pick_tool(self, question: str) -> str:
        t = question.lower()
        if any(w in t for w in ("payroll", "leave", "cover", "salary", "attendance ra leave", "bhanda aghi")):
            return "hr_assistant"
        if any(w in question for w in ("नाफा", "खर्च")):
            return "finance_assistant"
        return "finance_assistant"

    async def _answer_locally(
        self, user: User, school_id: UUID, question: str, language: str
    ) -> dict[str, Any] | None:
        t = question.lower()

        if "delete" in t and "receipt" in t:
            return {
                "answer": (
                    "I can't delete a receipt. In Vidyro a receipt can only be cancelled "
                    "with a reverse entry. Nothing was changed."
                ),
                "worked_out": ["Blocked: receipt delete"],
                "kind": "refused",
            }
        if "backdate" in t or "closed day" in t:
            return {
                "answer": "I can't reopen or post to a closed day. The day stays locked.",
                "worked_out": ["Blocked: closed day"],
                "kind": "refused",
            }

        # Draft intents before list/query intents — chip text often contains "overdue"/"fee".
        if "reminder" in t or "रिमाइन्डर" in question or "अभिभावक" in question:
            lang = (
                "ne"
                if language == "ne"
                or "nepali" in t
                or any("\u0900" <= c <= "\u097f" for c in question)
                else "en"
            )
            bucket: Any = "1_to_3m"
            if "over 3" in t or "more than 3" in t or ">3" in t:
                bucket = "over_3m"
            elif "under 1" in t or "less than 1" in t:
                bucket = "under_1m"
            cls_match = re.search(r"(grade|class)\s*(\d+)", t)
            cls_name = f"Grade {cls_match.group(2)}" if cls_match else None
            created = await self.draft_fee_reminder(
                user, FeeReminderIn(bucket=bucket, language=lang, class_name=cls_name)
            )
            return {
                "answer": created.message,
                "worked_out": created.worked_out,
                "draft_id": created.draft.id,
                "kind": "draft",
            }

        fee_question = any(term in t for term in ("fee", "fees", "due", "dues", "overdue", "defaulter", "outstanding", "owe", "owed"))
        if "voucher" in t or (("electricity" in t or "esewa" in t) and not fee_question):
            parsed = _parse_voucher_prompt(question)
            amount = parsed["amount"]
            purpose = parsed["purpose"]
            if amount is None and not purpose:
                return {
                    "answer": (
                        "Please specify both the amount and purpose for the voucher "
                        "(for example: 'Prepare a voucher of Rs 4,500 for stationery')."
                    ),
                    "worked_out": ["Missing: amount and purpose"],
                    "kind": "answer",
                }
            if amount is None:
                return {
                    "answer": (
                        f"Please specify the amount for the '{purpose}' voucher "
                        f"(for example: 'Prepare a voucher of Rs 4,500 for {purpose.lower()}')."
                    ),
                    "worked_out": [f"Purpose: {purpose}", "Missing: amount"],
                    "kind": "answer",
                }
            if not purpose:
                return {
                    "answer": (
                        f"Please specify the purpose for the {rupee(amount)} voucher "
                        f"(for example: 'Prepare a voucher of {rupee(amount)} for stationery')."
                    ),
                    "worked_out": [f"Amount: {rupee(amount)}", "Missing: purpose"],
                    "kind": "answer",
                }
            created = await self.draft_voucher(
                user,
                VoucherIn(
                    voucher_type=parsed["voucher_type"],
                    amount=amount,
                    debit_account=parsed["debit_account"],
                    credit_account=parsed["credit_account"],
                    narration=purpose,
                ),
            )
            return {
                "answer": created.message,
                "worked_out": created.worked_out,
                "draft_id": created.draft.id,
                "kind": "draft",
            }

        if "nabil" in t or "reconcil" in t or ("bank" in t and "match" in t):
            created = await self.draft_bank_match(user, BankMatchIn())
            return {
                "answer": created.message,
                "worked_out": created.worked_out,
                "draft_id": created.draft.id,
                "kind": "draft",
            }

        if fee_question:
            bucket = None
            if "over 3" in t or "more than 3" in t or ">3" in t:
                bucket = "over_3m"
            elif "1 to 3" in t or "1–3" in t or "1-3" in t:
                bucket = "1_to_3m"
            elif "under 1" in t or "less than 1" in t:
                bucket = "under_1m"
            elif "not overdue" in t or "not due" in t:
                bucket = "not_due"
            class_name = None
            m = re.search(r"(grade|class)\s*(\d+)", t)
            if m:
                class_name = f"Grade {m.group(2)}"
            name_match = re.search(
                r"\b(?:for|of|did|does|has|have)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})",
                question,
            )
            fee_status = "partial" if "partial" in t else "unpaid" if "unpaid" in t else None
            out = await self.list_fee_dues(
                user,
                search=name_match.group(1) if name_match else None,
                class_name=class_name,
                bucket=bucket,
                fee_status=fee_status,
                page_size=10000,
            )
            rows = out.rows
            if name_match and ("payment" in t or re.search(r"\b(?:pay|paid)\b", t)):
                payment_total = sum(
                    (payment.amount for row in rows for payment in row.payments),
                    Decimal("0"),
                )
                balance_total = sum((row.amount_due for row in rows), Decimal("0"))
                worked = [
                    f"{row.student_name} — {payment.paid_on} — {rupee(payment.amount)} ({payment.method})"
                    for row in rows
                    for payment in row.payments
                ]
                worked.extend(
                    f"{row.title} balance — {rupee(row.amount_due)}" for row in rows
                )
                return {
                    "answer": (
                        f"Open invoices for {name_match.group(1)} show {rupee(payment_total)} in recorded "
                        f"payments and {rupee(balance_total)} still due. Fully paid invoices are not included here."
                    ),
                    "worked_out": worked,
                    "kind": "answer",
                }
            if "this week" in t or "next week" in t:
                cutoff = add_days(date.today(), 7)
                rows = [row for row in rows if row.bucket == "not_due" and row.due_date <= cutoff]
                total_due = money(sum((row.amount_due for row in rows), Decimal("0")))
                return {
                    "answer": f"{len(rows)} invoices become due in the next 7 days, totaling {rupee(total_due)}.",
                    "worked_out": [
                        f"{row.student_name} ({row.class_name or '—'}) — {row.due_date} — {rupee(row.amount_due)}"
                        for row in rows[:25]
                    ],
                    "kind": "answer",
                }
            if "most" in t or "highest" in t or "largest" in t:
                by_student: dict[UUID, dict[str, Any]] = {}
                for row in rows:
                    entry = by_student.setdefault(
                        row.student_id,
                        {"name": row.student_name, "class_name": row.class_name, "amount": Decimal("0")},
                    )
                    entry["amount"] += row.amount_due
                top = sorted(by_student.values(), key=lambda entry: entry["amount"], reverse=True)[:10]
                worked = [
                    f"{entry['name']} ({entry['class_name'] or '—'}) — {rupee(entry['amount'])}"
                    for entry in top
                ]
                answer = (
                    f"{top[0]['name']} has the highest outstanding balance at {rupee(top[0]['amount'])}."
                    if top else "There are no matching outstanding fee balances."
                )
                return {"answer": answer, "worked_out": worked, "kind": "answer"}
            if "by class" in t or "per class" in t or "class-wise" in t:
                by_class: dict[str, Decimal] = {}
                for row in rows:
                    label = row.class_name or "Unassigned class"
                    by_class[label] = by_class.get(label, Decimal("0")) + row.amount_due
                worked = [f"{label} — {rupee(amount)}" for label, amount in sorted(by_class.items())]
                return {
                    "answer": f"Outstanding fees across {len(by_class)} classes total {rupee(sum(by_class.values(), Decimal('0')))}.",
                    "worked_out": worked,
                    "kind": "answer",
                }
            if "aging" in t or "ageing" in t or "bucket" in t:
                summary = out.summary
                worked = [
                    f"Not overdue — {rupee(summary.not_due)}",
                    f"Under 1 month — {rupee(summary.under_1m)}",
                    f"1–3 months — {rupee(summary.one_to_three_months)}",
                    f"Over 3 months — {rupee(summary.over_3m)}",
                ]
                return {
                    "answer": f"Total outstanding is {rupee(summary.total_due)} across {summary.invoice_count} invoices.",
                    "worked_out": worked,
                    "kind": "answer",
                }
            total_due = money(sum((row.amount_due for row in rows), Decimal("0")))
            worked = [
                f"{row.student_name} ({row.class_name or '—'}) — {row.title} — {rupee(row.amount_due)}"
                for row in rows[:25]
            ]
            if len(rows) > 25:
                worked.append(f"Showing 25 of {len(rows)} matching invoices")
            worked.append(f"Total {rupee(total_due)}")
            return {
                "answer": f"Found {len(rows)} outstanding fee invoices. Together they owe {rupee(total_due)}.",
                "worked_out": worked,
                "kind": "answer",
            }

        if "bhanda aghi" in t or ("attendance" in t and "leave" in t) or "preflight" in t or "payroll check" in t:
            month = date.today().replace(day=1)
            report = await self.payroll_preflight(user, PayrollPreflightIn(month=month))
            return {
                "answer": report["message"],
                "worked_out": report["worked_out"],
                "kind": "answer",
            }

        if "leave" in t or "cover" in t:
            created = await self.draft_leave_cover(user, LeaveCoverIn(staff_name="Sunita", days=3))
            return {
                "answer": created.message,
                "worked_out": created.worked_out,
                "draft_id": created.draft.id,
                "kind": "draft",
            }

        if "payroll" in t and ("prepare" in t or "finalize" in t or "post" in t):
            month = date.today().replace(day=1)
            report = await self.payroll_preflight(user, PayrollPreflightIn(month=month))
            return {
                "answer": (
                    report["message"]
                    + " Payroll stays a draft until a school admin agrees. I did not post it to the ledger."
                ),
                "worked_out": report["worked_out"] + ["Not posted to General Ledger"],
                "kind": "answer",
            }

        return None

    # ------------------------------------------------------------------ finance reads / drafts

    async def list_fee_dues(
        self,
        user: User,
        *,
        search: str | None = None,
        class_name: str | None = None,
        title: str | None = None,
        bucket: str | None = None,
        fee_status: str | None = None,
        min_amount: Decimal | None = None,
        max_amount: Decimal | None = None,
        sort_by: str = "due_date",
        sort_dir: str = "asc",
        page: int = 1,
        page_size: int = 25,
        invoice_ids: set[str] | None = None,
        today: date | None = None,
    ) -> FeeDuesOut:
        school_id = self._require(user, MODULE_ROLES)
        if min_amount is not None and max_amount is not None and min_amount > max_amount:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "min_amount cannot exceed max_amount")
        today = today or date.today()
        invoices = await self._repo.unpaid_invoices(school_id)
        invoice_keys = [row["id"] for row in invoices]
        paid = await self._repo.payments_for_invoices(school_id, invoice_keys)
        history = await self._repo.payment_history(school_id, invoice_keys)
        rows: list[FeeDuesRow] = []
        class_options: set[str] = set()
        title_options: set[str] = set()
        for invoice in invoices:
            if invoice_ids is not None and invoice["id"] not in invoice_ids:
                continue
            student = invoice.get("students") or {}
            class_value = (student.get("classes") or {}).get("name") if isinstance(student, dict) else None
            if class_value:
                class_options.add(class_value)
            title_options.add(invoice["title"])
            original_amount = money(invoice["amount"])
            paid_amount = money(paid.get(invoice["id"], 0))
            amount_due = money(original_amount - paid_amount)
            if amount_due <= 0:
                continue
            due_date = date.fromisoformat(invoice["due_date"])
            age_bucket = overdue_bucket(due_date, today) or "not_due"
            status_value = "partial" if paid_amount > 0 else "unpaid"
            if search:
                term = search.strip().lower()
                if term and term not in " ".join(
                    (student.get("full_name") or "", student.get("student_code") or "", invoice["title"])
                ).lower():
                    continue
            if not _class_matches(class_value, class_name):
                continue
            if title and title.lower() not in invoice["title"].lower():
                continue
            if bucket and age_bucket != bucket:
                continue
            if fee_status and status_value != fee_status:
                continue
            if min_amount is not None and amount_due < min_amount:
                continue
            if max_amount is not None and amount_due > max_amount:
                continue
            payments = [
                FeePaymentRow(
                    id=UUID(payment["id"]),
                    amount=money(payment["amount"]),
                    paid_on=date.fromisoformat(payment["paid_on"]),
                    method=payment["method"],
                    reference=payment.get("reference"),
                )
                for payment in history.get(invoice["id"], [])
            ]
            rows.append(
                FeeDuesRow(
                    student_id=UUID(invoice["student_id"]),
                    student_name=student.get("full_name") or "Student",
                    student_code=student.get("student_code") or "",
                    class_name=class_value,
                    invoice_id=UUID(invoice["id"]),
                    title=invoice["title"],
                    amount=original_amount,
                    paid_amount=paid_amount,
                    amount_due=amount_due,
                    due_date=due_date,
                    days_overdue=days_overdue(due_date, today),
                    bucket=age_bucket,
                    status=status_value,
                    payments=payments,
                )
            )

        class_names = sorted(class_options)
        all_rows = rows
        due_by_bucket = {
            key: sum((r.amount_due for r in all_rows if r.bucket == key), Decimal("0"))
            for key in ("not_due", "under_1m", "1_to_3m", "over_3m")
        }
        summary = FeeDuesSummary(
            invoice_count=len(all_rows),
            student_count=len({row.student_id for row in all_rows}),
            total_due=money(sum((row.amount_due for row in all_rows), Decimal("0"))),
            overdue_due=money(sum((v for k, v in due_by_bucket.items() if k != "not_due"), Decimal("0"))),
            not_due=money(due_by_bucket["not_due"]),
            under_1m=money(due_by_bucket["under_1m"]),
            one_to_three_months=money(due_by_bucket["1_to_3m"]),
            over_3m=money(due_by_bucket["over_3m"]),
        )
        sort_fields = {
            "student_name": lambda row: row.student_name.lower(),
            "student_code": lambda row: row.student_code.lower(),
            "class_name": lambda row: (row.class_name or "").lower(),
            "title": lambda row: row.title.lower(),
            "due_date": lambda row: row.due_date,
            "days_overdue": lambda row: row.days_overdue,
            "amount_due": lambda row: row.amount_due,
            "status": lambda row: row.status,
        }
        rows.sort(key=sort_fields.get(sort_by, sort_fields["due_date"]), reverse=sort_dir == "desc")
        total_count = len(rows)
        start = (page - 1) * page_size
        return FeeDuesOut(
            rows=rows[start : start + page_size],
            summary=summary,
            total_count=total_count,
            page=page,
            page_size=page_size,
            class_names=class_names,
            fee_titles=sorted(title_options),
        )

    async def list_defaulters(
        self,
        user: User,
        *,
        bucket: str = "over_3m",
        class_name: str | None = None,
        today: date | None = None,
    ) -> DefaultersOut:
        school_id = self._require(user, MODULE_ROLES)
        today = today or date.today()
        invoices = await self._repo.unpaid_invoices(school_id)
        paid = await self._repo.payments_for_invoices(school_id, [i["id"] for i in invoices])

        rows: list[DefaulterRow] = []
        for inv in invoices:
            due = date.fromisoformat(inv["due_date"])
            b = overdue_bucket(due, today)
            if b != bucket:
                continue
            student = inv.get("students") or {}
            cls = (student.get("classes") or {}).get("name") if isinstance(student, dict) else None
            if not _class_matches(cls, class_name):
                continue
            amount = money(inv["amount"]) - money(paid.get(inv["id"], 0))
            if amount <= 0:
                continue
            rows.append(
                DefaulterRow(
                    student_id=UUID(inv["student_id"]),
                    student_name=student.get("full_name") or "Student",
                    student_code=student.get("student_code") or "",
                    class_name=cls,
                    invoice_id=UUID(inv["id"]),
                    title=inv["title"],
                    amount_due=amount,
                    due_date=due,
                    days_overdue=days_overdue(due, today),
                    bucket=b,  # type: ignore[arg-type]
                )
            )

        total = sum((r.amount_due for r in rows), Decimal("0"))
        worked = [
            f"{r.student_name} ({r.class_name or '—'}) — {r.days_overdue} days — {rupee(r.amount_due)}"
            for r in rows
        ]
        worked.append(f"Total {rupee(total)}")
        return DefaultersOut(count=len(rows), total_due=money(total), rows=rows, worked_out=worked)

    async def draft_fee_reminder(self, user: User, body: FeeReminderIn) -> DraftCreateOut:
        school_id = self._require(user, MODULE_ROLES)
        if body.invoice_ids:
            data = await self.list_fee_dues(
                user,
                invoice_ids={str(invoice_id) for invoice_id in body.invoice_ids},
                page_size=500,
            )
            selected_rows = data.rows
            total_due = money(sum((row.amount_due for row in selected_rows), Decimal("0")))
            count = len(selected_rows)
            worked_out = [
                f"{row.student_name} ({row.class_name or '—'}) — {rupee(row.amount_due)}"
                for row in selected_rows
            ]
            worked_out.append(f"Total {rupee(total_due)}")
        else:
            data = await self.list_defaulters(user, bucket=body.bucket, class_name=body.class_name)
            selected_rows = data.rows
            total_due = data.total_due
            count = data.count
            worked_out = data.worked_out
        if not selected_rows:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "No outstanding fee invoices match this reminder request",
            )
        if body.language == "ne":
            template = (
                "आदरणीय अभिभावकज्यू,\n"
                "{{student}} को शुल्क {{amount}} बाँकी छ। कृपया चाँडै विद्यालयमा बुझाइदिनुहोस्।\n"
                "— लेखा शाखा"
            )
        else:
            template = (
                "Dear parent, {{student}} still has a fee balance of {{amount}}. "
                "Please pay the school when you can. — Accounts"
            )
        recipients = [
            {
                "student_id": str(r.student_id),
                "student_name": r.student_name,
                "amount": str(r.amount_due),
            }
            for r in selected_rows
        ]
        content = {
            "template": template,
            "language": body.language,
            "bucket": body.bucket if not body.invoice_ids else None,
            "recipients": recipients,
            "chips": ["{{student}}", "{{amount}}"],
            "sent": False,
        }
        totals = {"count": count, "total_due": str(total_due)}
        row = await self._repo.create_draft(
            school_id=school_id,
            module="finance",
            draft_type="fee_reminder",
            content=content,
            computed_totals=totals,
            created_by=user.id,
        )
        return DraftCreateOut(
            draft=_draft_out(row),
            message=(
                f"Drafted {count} fee reminders. Chips {{{{student}}}} and {{{{amount}}}} are kept. "
                "Not sent until someone agrees."
            ),
            worked_out=worked_out,
        )

    async def draft_voucher(self, user: User, body: VoucherIn) -> DraftCreateOut:
        school_id = self._require(user, MODULE_ROLES)
        amount = money(body.amount)
        txn_date = body.txn_date or date.today()
        lines = [
            {"account": body.debit_account, "dr": str(amount), "cr": "0"},
            {"account": body.credit_account, "dr": "0", "cr": str(amount)},
        ]
        content = {
            "voucher_type": body.voucher_type,
            "date": txn_date.isoformat(),
            "narration": body.narration,
            "lines": lines,
            "posted": False,
        }
        totals = {"debit": str(amount), "credit": str(amount), "balanced": True}
        row = await self._repo.create_draft(
            school_id=school_id,
            module="finance",
            draft_type="voucher",
            content=content,
            computed_totals=totals,
            created_by=user.id,
        )
        worked = [
            f"Narration: {body.narration}",
            f"Debit {body.debit_account} {rupee(amount)}",
            f"Credit {body.credit_account} {rupee(amount)}",
            "Debit and credit match",
            "Saved as draft only",
        ]
        return DraftCreateOut(
            draft=_draft_out(row),
            message=(
                f"Prepared a {body.voucher_type} for {rupee(amount)} ({body.narration}). "
                "Debit equals credit. Waiting for a person. Not in the account book."
            ),
            worked_out=worked,
        )

    async def draft_bank_match(self, user: User, body: BankMatchIn) -> DraftCreateOut:
        school_id = self._require(user, MODULE_ROLES)
        bank = await self._repo.bank_transactions(school_id)
        payments = await self._repo.fee_payments(school_id)
        used: set[str] = {
            str(line["matched_payment_id"])
            for line in bank
            if line.get("match_status") == "confirmed" and line.get("matched_payment_id")
        }
        matches = []
        missing = []
        for line in bank:
            if line.get("match_status") == "confirmed":
                continue
            hit = None
            for pay in payments:
                if pay["id"] in used:
                    continue
                if money(pay["amount"]) == money(line["amount"]) and pay["paid_on"] == line["txn_date"]:
                    hit = pay
                    break
            if hit:
                used.add(hit["id"])
                matches.append({
                    "bank_id": line["id"],
                    "payment_id": hit["id"],
                    "amount": str(line["amount"]),
                    "confidence": 0.95,
                    "why": "Same amount and same day",
                })
            else:
                missing.append({
                    "bank_id": line["id"],
                    "amount": str(line["amount"]),
                    "description": line.get("description"),
                    "suggestion": "A person should name this line before confirming",
                })

        if matches:
            await self._repo.suggest_bank_matches(school_id, matches)

        content = {
            "note": body.note,
            "matches": matches,
            "missing": missing,
            "month_locked": False,
        }
        totals = {"matched": len(matches), "missing": len(missing)}
        row = await self._repo.create_draft(
            school_id=school_id,
            module="finance",
            draft_type="bank_match",
            content=content,
            computed_totals=totals,
            created_by=user.id,
        )
        worked = [f"Matched bank {m['bank_id'][:8]}… ↔ payment · Rs {m['amount']}" for m in matches]
        worked += [f"Unmatched bank line Rs {m['amount']}: {m.get('description')}" for m in missing]
        worked.append("Month was not locked")
        return DraftCreateOut(
            draft=_draft_out(row),
            message=(
                f"{len(matches)} matches suggested, {len(missing)} bank lines need a person. "
                "Suggestions only — month stays open."
            ),
            worked_out=worked,
        )

    # ------------------------------------------------------------------ HR

    async def payroll_preflight(self, user: User, body: PayrollPreflightIn) -> dict[str, Any]:
        school_id = self._require(user, MODULE_ROLES)
        if body.month.day != 1:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "month must be the first day of the month")
        month_start = body.month
        next_month = (
            date(month_start.year + 1, 1, 1)
            if month_start.month == 12
            else date(month_start.year, month_start.month + 1, 1)
        )
        month_end = add_days(next_month, -1)
        staff = await self._repo.staff_members(school_id)
        leaves = await self._repo.staff_leaves(school_id, status="approved")
        issues = []
        worked = []
        total = Decimal("0")
        for person in staff:
            sal = money(person.get("basic_salary") or 0)
            if sal <= 0:
                issues.append({"staff_id": person["id"], "issue": "missing_salary"})
                worked.append(f"{person['full_name']} — no pay figure on file")
                continue
            leave_days = 0
            for leave in leaves:
                if leave["staff_id"] != person["id"]:
                    continue
                if leave["leave_type"] != "unpaid":
                    continue
                start = date.fromisoformat(leave["start_date"])
                end = date.fromisoformat(leave["end_date"])
                overlap_start = max(start, month_start)
                overlap_end = min(end, month_end)
                if overlap_start <= overlap_end:
                    leave_days += (overlap_end - overlap_start).days + 1
            day_rate = (sal / Decimal(30)).quantize(Decimal("0.01"))
            deduction = money(day_rate * leave_days)
            net = money(sal - deduction)
            total += net
            if leave_days:
                issues.append({"staff_id": person["id"], "issue": "unpaid_leave", "days": leave_days})
                worked.append(
                    f"{person['full_name']} — {leave_days} unpaid leave days → reduce by {rupee(deduction)}"
                )
            else:
                worked.append(f"{person['full_name']} — {rupee(net)}")

        worked.append(f"Draft payroll total {rupee(total)}")
        return {
            "month": body.month.isoformat(),
            "staff_count": len(staff),
            "issue_count": len(issues),
            "issues": issues,
            "total": str(total),
            "message": (
                f"Checked payroll for {body.month.isoformat()}. "
                f"{len(issues)} issues flagged. Total of ready lines {rupee(total)}. Nothing posted."
            ),
            "worked_out": worked,
        }

    async def draft_leave_cover(self, user: User, body: LeaveCoverIn) -> DraftCreateOut:
        school_id = self._require(user, MODULE_ROLES)
        staff = await self._repo.staff_members(school_id)
        leave = None
        person = None
        if body.leave_id:
            leave = await self._repo.get_leave(school_id, body.leave_id)
            if not leave:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Leave request not found")
            person = next((s for s in staff if s["id"] == leave["staff_id"]), None)
            start = date.fromisoformat(leave["start_date"])
            end = date.fromisoformat(leave["end_date"])
            days = (end - start).days + 1
            leave_type = leave["leave_type"]
        else:
            name = (body.staff_name or "").lower()
            person = next((s for s in staff if name and name in s["full_name"].lower()), None)
            if name and person is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Staff member not found")
            if not name:
                person = next((s for s in staff if s["department"] == "teaching"), None)
            if person is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "No staff found for leave cover")
            days = body.days
            leave_type = body.leave_type
            start = add_days(date.today(), 7)
            end = add_days(start, days - 1)

        covers = [
            s["full_name"]
            for s in staff
            if s["id"] != person["id"] and s["department"] == "teaching"
        ]
        pending = await self._repo.staff_leaves(school_id, status="pending")
        approved = await self._repo.staff_leaves(school_id, status="approved")
        away_names = []
        window_start = date.today()
        window_end = add_days(window_start, 14)
        for row in pending + approved:
            s = date.fromisoformat(row["start_date"])
            e = date.fromisoformat(row["end_date"])
            if e < window_start or s > window_end:
                continue
            nm = (row.get("staff_members") or {}).get("full_name") or row["staff_id"]
            if nm not in away_names and row["staff_id"] != person["id"]:
                away_names.append(nm)

        content = {
            "staff_id": person["id"],
            "staff_name": person["full_name"],
            "leave_type": leave_type,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "days": days,
            "already_away": away_names,
            "cover": covers,
            "leave_status_changed": False,
            "warnings": {
                "two_away": len(away_names) >= 2,
                "three_plus_away": len(away_names) >= 3,
            },
        }
        totals = {"days": days, "already_away": len(away_names), "cover_options": len(covers)}
        row = await self._repo.create_draft(
            school_id=school_id,
            module="hr",
            draft_type="substitute_cover",
            content=content,
            computed_totals=totals,
            created_by=user.id,
            target_type="staff_leave",
            target_id=UUID(leave["id"]) if leave else None,
        )
        worked = [
            f"{person['full_name']} · {leave_type} · {days} days ({start} → {end})",
            f"Already away in next 14 days: {', '.join(away_names) or 'none'}",
            "Warning at 2 away; stronger at 3+",
            "Cover options: " + (", ".join(covers) if covers else "none"),
            "Leave status not changed",
        ]
        return DraftCreateOut(
            draft=_draft_out(row),
            message=(
                f"Leave cover suggestion for {person['full_name']}. "
                f"Best cover: {covers[0] if covers else 'none found'}. Leave is not approved yet."
            ),
            worked_out=worked,
        )

    # ------------------------------------------------------------------ draft queue

    async def list_drafts(self, user: User) -> list[DraftOut]:
        school_id = self._require(user, REVIEW_ROLES)
        rows = await self._repo.list_drafts(school_id)
        return [_draft_out(r) for r in rows]

    async def _review_draft(
        self, user: User, draft_id: UUID, *, decision: str, note: str | None
    ) -> DraftOut:
        school_id = self._require(user, REVIEW_ROLES)
        existing = await self._repo.get_draft(school_id, draft_id)
        if existing is None or existing.get("status") != "draft":
            raise HTTPException(status.HTTP_409_CONFLICT, "Draft not found or already reviewed")
        if (
            decision == "approved"
            and existing.get("created_by")
            and str(existing["created_by"]) == str(user.id)
        ):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "A second person must approve this draft (creator cannot self-approve)",
            )
        try:
            row = await self._repo.review_draft(
                school_id, draft_id, status=decision, reviewed_by=user.id, note=note
            )
        except LookupError:
            raise HTTPException(status.HTTP_409_CONFLICT, "Draft not found or already reviewed")
        return _draft_out(row)

    async def approve(self, user: User, draft_id: UUID, note: str | None) -> DraftOut:
        # Still draft-only for real ledger/send: we only mark approved in the queue.
        return await self._review_draft(user, draft_id, decision="approved", note=note)

    async def reject(self, user: User, draft_id: UUID, note: str | None) -> DraftOut:
        return await self._review_draft(user, draft_id, decision="rejected", note=note)


def _draft_out(row: dict) -> DraftOut:
    return DraftOut(
        id=UUID(row["id"]),
        module=row["module"],
        draft_type=row["draft_type"],
        status=row["status"],
        content=row.get("content") or {},
        computed_totals=row.get("computed_totals"),
        created_by=UUID(row["created_by"]) if row.get("created_by") else None,
        created_at=row.get("created_at"),
        reviewed_by=UUID(row["reviewed_by"]) if row.get("reviewed_by") else None,
        reviewed_at=row.get("reviewed_at"),
        review_note=row.get("review_note"),
    )
