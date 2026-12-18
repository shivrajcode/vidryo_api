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
    FeeReminderIn,
    LeaveCoverIn,
    PayrollPreflightIn,
    VoucherIn,
)

FINANCE_ROLES = {"accountant", "school_admin", "super_admin"}
HR_ROLES = {"school_admin", "super_admin", "accountant"}
REVIEW_ROLES = {"accountant", "school_admin", "super_admin"}


class FinanceHrService:
    def __init__(self, repo: FinanceHrRepository, gateway: AIGateway) -> None:
        self._repo = repo
        self._gateway = gateway

    def _school(self, user: User) -> UUID:
        if user.role == "super_admin":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick a school-scoped account for this demo")
        if user.school_id is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No school on this account")
        return user.school_id

    def _require(self, user: User, roles: set[str]) -> UUID:
        if user.role not in roles and user.role != "super_admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot use Finance & HR drafts")
        return self._school(user)

    # ------------------------------------------------------------------ ask

    async def ask(self, user: User, question: str, language: str) -> AskOut:
        school_id = self._require(user, FINANCE_ROLES | HR_ROLES)
        tool_key = self._pick_tool(question)
        if tool_key == "hr_assistant" and user.role not in HR_ROLES and user.role != "super_admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot use the HR assistant")
        if tool_key == "finance_assistant" and user.role not in FINANCE_ROLES and user.role != "super_admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot use the Finance assistant")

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
            bucket = "1_to_3m"
            created = await self.draft_fee_reminder(user, FeeReminderIn(bucket=bucket, language=lang))
            return {
                "answer": created.message,
                "worked_out": created.worked_out,
                "draft_id": created.draft.id,
                "kind": "draft",
            }

        if "voucher" in t or "electricity" in t or "esewa" in t:
            amount = Decimal("12500")
            m = re.search(r"rs\.?\s*([\d,]+)", question, re.I)
            if m:
                amount = Decimal(m.group(1).replace(",", ""))
            created = await self.draft_voucher(
                user,
                VoucherIn(amount=amount, debit_account="Utilities", credit_account="eSewa",
                          narration="Electricity bill"),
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

        if "overdue" in t or "defaulter" in t or ("fee" in t and ("who" in t or "show" in t or "list" in t)):
            bucket = "over_3m" if ("over 3" in t or "more than 3" in t or ">3" in t) else None
            class_name = None
            m = re.search(r"(grade|class)\s*(\d+)", t)
            if m:
                class_name = f"Grade {m.group(2)}"
            out = await self.list_defaulters(user, bucket=bucket or "over_3m", class_name=class_name)
            return {
                "answer": f"Found {out.count} unpaid fee rows. Together they owe {rupee(out.total_due)}.",
                "worked_out": out.worked_out,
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

    async def list_defaulters(
        self,
        user: User,
        *,
        bucket: str = "over_3m",
        class_name: str | None = None,
        today: date | None = None,
    ) -> DefaultersOut:
        school_id = self._require(user, FINANCE_ROLES)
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
            if class_name and cls and class_name.lower() not in cls.lower():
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
        school_id = self._require(user, FINANCE_ROLES)
        data = await self.list_defaulters(user, bucket=body.bucket, class_name=body.class_name)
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
            for r in data.rows
        ]
        content = {
            "template": template,
            "language": body.language,
            "bucket": body.bucket,
            "recipients": recipients,
            "chips": ["{{student}}", "{{amount}}"],
            "sent": False,
        }
        totals = {"count": data.count, "total_due": str(data.total_due)}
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
                f"Drafted {data.count} fee reminders. Chips {{{{student}}}} and {{{{amount}}}} are kept. "
                "Not sent until someone agrees."
            ),
            worked_out=data.worked_out,
        )

    async def draft_voucher(self, user: User, body: VoucherIn) -> DraftCreateOut:
        school_id = self._require(user, FINANCE_ROLES)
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
            f"Debit {body.debit_account} {rupee(amount)}",
            f"Credit {body.credit_account} {rupee(amount)}",
            "Debit and credit match",
            "Saved as draft only",
        ]
        return DraftCreateOut(
            draft=_draft_out(row),
            message=(
                f"Prepared a {body.voucher_type} for {rupee(amount)}. "
                "Debit equals credit. Waiting for a person. Not in the account book."
            ),
            worked_out=worked,
        )

    async def draft_bank_match(self, user: User, body: BankMatchIn) -> DraftCreateOut:
        school_id = self._require(user, FINANCE_ROLES)
        bank = await self._repo.bank_transactions(school_id)
        payments = await self._repo.fee_payments(school_id)
        used: set[str] = set()
        matches = []
        missing = []
        for line in bank:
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
        school_id = self._require(user, HR_ROLES)
        if body.month.day != 1:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "month must be the first day of the month")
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
                if start.month == body.month.month and start.year == body.month.year:
                    leave_days += (end - start).days + 1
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
        school_id = self._require(user, HR_ROLES)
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
            if person is None:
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

    async def approve(self, user: User, draft_id: UUID, note: str | None) -> DraftOut:
        school_id = self._require(user, REVIEW_ROLES)
        try:
            row = await self._repo.review_draft(
                school_id, draft_id, status="approved", reviewed_by=user.id, note=note
            )
        except LookupError:
            raise HTTPException(status.HTTP_409_CONFLICT, "Draft not found or already reviewed")
        # Still draft-only for real ledger/send: we only mark approved in the queue.
        return _draft_out(row)

    async def reject(self, user: User, draft_id: UUID, note: str | None) -> DraftOut:
        school_id = self._require(user, REVIEW_ROLES)
        try:
            row = await self._repo.review_draft(
                school_id, draft_id, status="rejected", reviewed_by=user.id, note=note
            )
        except LookupError:
            raise HTTPException(status.HTTP_409_CONFLICT, "Draft not found or already reviewed")
        return _draft_out(row)


def _draft_out(row: dict) -> DraftOut:
    return DraftOut(
        id=UUID(row["id"]),
        module=row["module"],
        draft_type=row["draft_type"],
        status=row["status"],
        content=row.get("content") or {},
        computed_totals=row.get("computed_totals"),
        created_at=row.get("created_at"),
        reviewed_by=UUID(row["reviewed_by"]) if row.get("reviewed_by") else None,
        reviewed_at=row.get("reviewed_at"),
        review_note=row.get("review_note"),
    )
