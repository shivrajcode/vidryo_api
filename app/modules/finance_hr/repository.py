"""Supabase reads/writes for finance_hr. Always filter by school_id."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from supabase import AsyncClient


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class FinanceHrRepository:
    def __init__(self, sb: AsyncClient) -> None:
        self._sb = sb

    async def unpaid_invoices(self, school_id: UUID) -> list[dict]:
        rows: list[dict] = []
        offset = 0
        while True:
            res = (
                await self._sb.table("fee_invoices")
                .select("id, student_id, title, amount, due_date, status, students(full_name, student_code, class_id, classes(name))")
                .eq("school_id", str(school_id))
                .in_("status", ["unpaid", "partial"])
                .order("id")
                .range(offset, offset + 999)
                .execute()
            )
            batch = res.data or []
            rows.extend(batch)
            if len(batch) < 1000:
                return rows
            offset += 1000

    async def payments_for_invoices(self, school_id: UUID, invoice_ids: list[str]) -> dict[str, Decimal]:
        if not invoice_ids:
            return {}
        paid: dict[str, Decimal] = {}
        for i in range(0, len(invoice_ids), 500):
            offset = 0
            while True:
                res = (
                    await self._sb.table("fee_payments")
                    .select("invoice_id, amount")
                    .eq("school_id", str(school_id))
                    .in_("invoice_id", invoice_ids[i : i + 500])
                    .order("id")
                    .range(offset, offset + 999)
                    .execute()
                )
                batch = res.data or []
                for row in batch:
                    iid = row["invoice_id"]
                    paid[iid] = paid.get(iid, Decimal("0")) + Decimal(str(row["amount"]))
                if len(batch) < 1000:
                    break
                offset += 1000
        return paid

    async def payment_history(self, school_id: UUID, invoice_ids: list[str]) -> dict[str, list[dict]]:
        history: dict[str, list[dict]] = {}
        for i in range(0, len(invoice_ids), 500):
            offset = 0
            while True:
                res = (
                    await self._sb.table("fee_payments")
                    .select("id, invoice_id, amount, paid_on, method, reference")
                    .eq("school_id", str(school_id))
                    .in_("invoice_id", invoice_ids[i : i + 500])
                    .order("paid_on", desc=True)
                    .order("id")
                    .range(offset, offset + 999)
                    .execute()
                )
                batch = res.data or []
                for row in batch:
                    history.setdefault(row["invoice_id"], []).append(row)
                if len(batch) < 1000:
                    break
                offset += 1000
        return history

    async def fee_payments(self, school_id: UUID) -> list[dict]:
        res = (
            await self._sb.table("fee_payments")
            .select("id, amount, paid_on, method, reference")
            .eq("school_id", str(school_id))
            .order("paid_on")
            .execute()
        )
        return res.data or []

    async def bank_transactions(self, school_id: UUID) -> list[dict]:
        res = (
            await self._sb.table("bank_transactions")
            .select("*")
            .eq("school_id", str(school_id))
            .order("txn_date")
            .execute()
        )
        return res.data or []

    async def staff_members(self, school_id: UUID) -> list[dict]:
        res = (
            await self._sb.table("staff_members")
            .select("id, full_name, designation, department, basic_salary, is_active")
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .execute()
        )
        return res.data or []

    async def staff_leaves(self, school_id: UUID, status: str | None = None) -> list[dict]:
        q = (
            self._sb.table("staff_leaves")
            .select("id, staff_id, start_date, end_date, leave_type, status, reason, staff_members(full_name)")
            .eq("school_id", str(school_id))
        )
        if status:
            q = q.eq("status", status)
        res = await q.order("start_date").execute()
        return res.data or []

    async def get_leave(self, school_id: UUID, leave_id: UUID) -> dict | None:
        res = (
            await self._sb.table("staff_leaves")
            .select("id, staff_id, start_date, end_date, leave_type, status, staff_members(full_name, department)")
            .eq("school_id", str(school_id))
            .eq("id", str(leave_id))
            .maybe_single()
            .execute()
        )
        return res.data if res else None

    async def payroll_run(self, school_id: UUID, month: date) -> dict | None:
        res = (
            await self._sb.table("payroll_runs")
            .select("*")
            .eq("school_id", str(school_id))
            .eq("month", month.isoformat())
            .maybe_single()
            .execute()
        )
        return res.data if res else None

    async def create_draft(
        self,
        *,
        school_id: UUID,
        module: str,
        draft_type: str,
        content: dict[str, Any],
        computed_totals: dict[str, Any] | None,
        created_by: UUID,
        ai_request_id: UUID | None = None,
        target_type: str | None = None,
        target_id: UUID | None = None,
    ) -> dict:
        row = {
            "school_id": str(school_id),
            "module": module,
            "draft_type": draft_type,
            "content": content,
            "computed_totals": computed_totals,
            "status": "draft",
            "created_by": str(created_by),
            "ai_request_id": str(ai_request_id) if ai_request_id else None,
            "target_type": target_type,
            "target_id": str(target_id) if target_id else None,
        }
        res = await self._sb.table("drafts").insert(row).execute()
        return (res.data or [row])[0]

    async def list_drafts(self, school_id: UUID, module: str | None = None) -> list[dict]:
        q = (
            self._sb.table("drafts")
            .select("*")
            .eq("school_id", str(school_id))
            .order("created_at", desc=True)
            .limit(50)
        )
        if module:
            q = q.eq("module", module)
        res = await q.execute()
        return res.data or []

    async def get_draft(self, school_id: UUID, draft_id: UUID) -> dict | None:
        res = (
            await self._sb.table("drafts")
            .select("*")
            .eq("school_id", str(school_id))
            .eq("id", str(draft_id))
            .maybe_single()
            .execute()
        )
        return res.data if res else None

    async def review_draft(
        self,
        school_id: UUID,
        draft_id: UUID,
        *,
        status: str,
        reviewed_by: UUID,
        note: str | None,
    ) -> dict:
        payload = {
            "status": status,
            "reviewed_by": str(reviewed_by),
            "reviewed_at": _now(),
            "review_note": note,
            "updated_at": _now(),
        }
        res = (
            await self._sb.table("drafts")
            .update(payload)
            .eq("school_id", str(school_id))
            .eq("id", str(draft_id))
            .eq("status", "draft")
            .execute()
        )
        rows = res.data or []
        if not rows:
            raise LookupError("draft not found or already reviewed")
        return rows[0]

    async def suggest_bank_matches(self, school_id: UUID, suggestions: list[dict]) -> None:
        for item in suggestions:
            await (
                self._sb.table("bank_transactions")
                .update({
                    "match_status": "suggested",
                    "match_confidence": item["confidence"],
                    "matched_payment_id": item.get("payment_id"),
                })
                .eq("school_id", str(school_id))
                .eq("id", item["bank_id"])
                .execute()
            )
