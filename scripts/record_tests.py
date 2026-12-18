"""Run Shivraj's module test cases and record pass/fail in test_cases / test_runs.

    python -m scripts.record_tests --label week2-day4

Each test case maps to one or more pytest tests (all must pass). Results are
written to the shared Supabase tables so the team can see them in one place.
"""

from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from app.core.supabase import init_supabase

MODULE, OWNER = "ai_layer", "Shivraj"


@dataclass(frozen=True)
class Case:
    code: str
    title: str
    role: str | None
    input: str
    expected: str
    tests: tuple[str, ...]  # "file.py::test_name" (parametrized variants are included)


CASES: tuple[Case, ...] = (
    Case("AI-01", "Role without permission is blocked", "parent",
         "Parent calls the report_card_comment tool", "403, logged as blocked_permission, no AI call",
         ("test_ai_gateway.py::test_role_not_allowed_is_blocked_and_logged",)),
    Case("AI-02", "Student names and IDs masked before AI", "teacher",
         "Prompt with 'Ram Sharma (STU-001)' and a phone number", "AI receives only [STUDENT_1]/[ID_1]/[PHONE_1]; answer has real name; log masked",
         ("test_ai_gateway.py::test_ai_never_sees_real_names_or_ids_and_answer_is_unmasked",
          "test_ai_masking.py::test_masks_names_and_ids",
          "test_ai_masking.py::test_unmask_round_trip_including_missing_brackets")),
    Case("AI-03", "Phone numbers and emails masked", "teacher",
         "Text with 9812345678, +977-9801234567, parent@example.com", "All replaced by placeholders",
         ("test_ai_masking.py::test_masks_phone_and_email_without_terms",)),
    Case("AI-04", "Rule answers before AI (cost 0)", "teacher",
         "'when is fee due' on a tool with a rule handler", "route rule_based, no AI call, cost 0",
         ("test_ai_gateway.py::test_rule_handler_used_before_ai",
          "test_ai_gateway.py::test_no_ai_handler_answers_without_ai")),
    Case("AI-05", "Rule-only tool never calls AI", "teacher",
         "Question a rule-only tool cannot answer", "422 cannot answer, logged, no AI call",
         ("test_ai_gateway.py::test_tool_without_ai_route_never_calls_ai",)),
    Case("AI-06", "School over monthly limit is blocked", "teacher",
         "AI request when month cost >= limit", "429, logged as blocked_limit, no AI call",
         ("test_ai_gateway.py::test_over_limit_hard_block", "test_ai_gateway.py::test_daily_limit_blocks")),
    Case("AI-07", "Every request logged with tokens, cost and time", "teacher",
         "Successful AI request", "ai_requests row with tokens, cost computed in code, latency",
         ("test_ai_gateway.py::test_success_logs_tokens_cost_and_latency",)),
    Case("AI-08", "AI provider failure handled", "teacher",
         "Provider returns HTTP 500", "503 with a clean message; error logged",
         ("test_ai_gateway.py::test_provider_error_logged_and_clean_message",)),
    Case("CM-01", "Only admins can see the cost meter", "teacher",
         "Teacher/parent/student/accountant/staff open the cost meter", "403",
         ("test_cost_meter.py::test_other_roles_blocked",)),
    Case("CM-02", "School admin sees only own school", "school_admin",
         "School admin requests another school's usage", "403",
         ("test_cost_meter.py::test_school_admin_only_own_school",)),
    Case("RC-01", "Report-card facts calculated by code", "teacher",
         "Marks 82/91/64/35 and previous exam", "average 68.0%, trend +6.0, strongest/weakest correct",
         ("test_report_card_facts.py::test_averages_strengths_and_weaknesses_from_marks",
          "test_report_card_facts.py::test_trend_against_previous_exam")),
    Case("RC-02", "Unapproved comment cannot be printed", "teacher",
         "Print a class with only draft comments", "0 items printed",
         ("test_report_card_service.py::test_cannot_print_unapproved",)),
    Case("RC-03", "Approved comment is locked", "teacher",
         "Edit, reject or regenerate after approval", "409 for each",
         ("test_report_card_service.py::test_approved_comment_is_locked",)),
    Case("RC-04", "Teacher limited to own classes", "teacher",
         "Teacher generates for a class they do not teach", "403",
         ("test_report_card_service.py::test_teacher_who_does_not_teach_class_is_blocked",)),
)


def run_pytest() -> dict[str, tuple[bool, float, str]]:
    """Return {"file.py::test_name[param]": (passed, seconds, message)}."""
    with tempfile.TemporaryDirectory() as tmp:
        xml_path = Path(tmp) / "junit.xml"
        subprocess.run([sys.executable, "-m", "pytest", "-q", f"--junitxml={xml_path}", "tests"], check=False)
        results = {}
        for tc in ET.parse(xml_path).getroot().iter("testcase"):
            file = tc.get("classname", "").split(".")[-1] + ".py"
            # explicit None checks: an Element with no children is falsy
            failure = tc.find("failure")
            if failure is None:
                failure = tc.find("error")
            results[f"{file}::{tc.get('name')}"] = (
                failure is None and tc.find("skipped") is None,
                float(tc.get("time", 0)),
                (failure.get("message") if failure is not None else "passed") or "failed",
            )
        return results


def evaluate(case: Case, results: dict[str, tuple[bool, float, str]]) -> tuple[bool, int, str]:
    matched = [(k, v) for t in case.tests for k, v in results.items() if k == t or k.startswith(t + "[")]
    if len(matched) < len(case.tests):
        return False, 0, "test not found"
    passed = all(v[0] for _, v in matched)
    ms = int(sum(v[1] for _, v in matched) * 1000)
    detail = "; ".join(f"{k.split('::')[1]}: {v[2]}" for k, v in matched if not v[0])
    return passed, ms, detail or f"{len(matched)} test(s) passed"


async def record(label: str, results: dict) -> None:
    sb = await init_supabase()
    rows = await sb.table("test_cases").upsert([
        {"module": MODULE, "owner": OWNER, "name": f"{c.code} {c.title}", "language": "en", "role": c.role,
         "input": c.input, "expected": c.expected, "tags": ["week2", c.code.split("-")[0].lower()]}
        for c in CASES
    ], on_conflict="module,name,language").execute()
    ids = {r["name"]: r["id"] for r in rows.data}

    runs, passed = [], 0
    for c in CASES:
        ok, ms, detail = evaluate(c, results)
        passed += ok
        runs.append({"test_case_id": ids[f"{c.code} {c.title}"], "run_label": label, "passed": ok,
                     "actual_output": detail[:1000], "latency_ms": ms, "run_by": OWNER})
        print(f"{'PASS' if ok else 'FAIL'}  {c.code}  {c.title}")
    await sb.table("test_runs").insert(runs).execute()
    print(f"\n{passed}/{len(CASES)} passed. Recorded as run '{label}'.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True, help="run label, e.g. week2-day4")
    args = ap.parse_args()
    asyncio.run(record(args.label, run_pytest()))


if __name__ == "__main__":
    main()
