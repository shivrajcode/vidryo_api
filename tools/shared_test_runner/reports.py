"""Console summaries and JSON / CSV exports."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Iterable

from .models import RunRecord, RunnerError
from .redaction import scrub_patterns
from .suite_loader import MODULES

CSV_COLUMNS = (
    "run_id",
    "module",
    "test_case_id",
    "test_case_name",
    "owner",
    "run_by",
    "environment",
    "started_at",
    "completed_at",
    "duration_ms",
    "response_time_ms",
    "http_status",
    "status",
    "expected_result",
    "actual_result",
    "error_details",
)
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def module_label(module: str) -> str:
    info = MODULES.get(module)
    return f"{info.label} ({module})" if info else module


def _clip(text: str, width: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= width else text[: width - 3] + "..."


def _fmt_ms(value) -> str:
    return "-" if value is None else f"{value:.1f}"


# ------------------------------------------------------------------ console


def format_summary(record: RunRecord) -> str:
    s = record.summary
    lines = [
        f"Run ID      : {record.run_id}",
        f"Module      : {module_label(record.module)}",
        f"Environment : {record.environment} ({record.base_url})",
        f"Run by      : {record.run_by}",
        f"Started     : {record.started_at}",
        f"Completed   : {record.completed_at}",
        "",
    ]
    lines += format_results_table(record.results)
    lines += [
        "",
        "Summary",
        f"  Total tests         : {s['total']}",
        f"  Passed              : {s['passed']}",
        f"  Failed              : {s['failed']}",
        f"  Blocked             : {s['blocked']}",
        f"  Pass percentage     : {s['pass_percentage']}% of all tests"
        f" ({s['pass_percentage_of_executed']}% of executed tests)",
        f"  Total execution time: {s['total_execution_ms']:.1f} ms",
        f"  Response time       : avg {_fmt_ms(s['avg_response_ms'])} ms, max {_fmt_ms(s['max_response_ms'])} ms",
    ]
    return "\n".join(lines)


def format_results_table(results: Iterable) -> list[str]:
    rows = [("ID", "Name", "Status", "HTTP", "Time ms", "Detail")]
    for r in results:
        rows.append(
            (
                r.test_case_id,
                _clip(r.test_case_name, 32),
                r.status,
                str(r.http_status or "-"),
                _fmt_ms(r.response_time_ms),
                _clip(r.error_details, 70),
            )
        )
    widths = [max(len(row[i]) for row in rows) for i in range(5)]
    out = []
    for n, row in enumerate(rows):
        head = "  ".join(row[i].ljust(widths[i]) for i in range(5))
        out.append((head + "  " + row[5]).rstrip())
        if n == 0:
            out.append("  ".join("-" * w for w in widths) + "  ------")
    return out


def format_history(records: list[RunRecord]) -> str:
    if not records:
        return "No runs recorded yet."
    rows = [("Run ID", "Module", "Started (UTC)", "Env", "Run by", "Total", "Pass", "Fail", "Blkd", "Pass %")]
    for r in records:
        s = r.summary
        rows.append(
            (
                r.run_id,
                r.module,
                r.started_at[:19].replace("T", " "),
                r.environment,
                _clip(r.run_by, 16),
                str(s["total"]),
                str(s["passed"]),
                str(s["failed"]),
                str(s["blocked"]),
                f"{s['pass_percentage']}",
            )
        )
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = []
    for n, row in enumerate(rows):
        lines.append("  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip())
        if n == 0:
            lines.append("  ".join("-" * w for w in widths))
    return "\n".join(lines)


def format_result_details(record: RunRecord, status: str | None = None) -> str:
    out = []
    for r in record.results:
        if status and r.status != status:
            continue
        out += [
            f"[{r.status}] {r.test_case_id} - {r.test_case_name}  (owner: {r.owner})",
            f"  Expected : {r.expected_result}",
            f"  Actual   : {r.actual_result}",
        ]
        if r.error_details:
            out.append(f"  Reason   : {r.error_details}")
        out.append(
            f"  Timing   : started {r.started_at}, duration {r.duration_ms:.1f} ms, "
            f"response {_fmt_ms(r.response_time_ms)} ms"
        )
        out.append("")
    return "\n".join(out).rstrip() or "No matching results."


# ------------------------------------------------------------------ exports


def _csv_cell(value):
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value  # stop Excel treating response text as a formula
    return value


def to_json(record: RunRecord) -> str:
    return scrub_patterns(json.dumps(record.to_dict(), indent=2, ensure_ascii=False)) + "\n"


def to_csv(record: RunRecord) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, lineterminator="\r\n")
    writer.writeheader()
    for r in record.results:
        row = r.to_dict()
        row.update(run_by=record.run_by, environment=record.environment)
        writer.writerow({c: _csv_cell(row.get(c, "")) for c in CSV_COLUMNS})
    return scrub_patterns(buffer.getvalue())


def write_export(record: RunRecord, fmt: str, path: Path | str) -> Path:
    """Write the run as 'json' or 'csv'. CSV uses a UTF-8 BOM so Excel shows Nepali text correctly."""
    fmt = fmt.lower()
    if fmt not in ("json", "csv"):
        raise RunnerError("Export format must be 'json' or 'csv'")
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if fmt == "json":
            path.write_text(to_json(record), encoding="utf-8", newline="\n")
        else:
            path.write_text(to_csv(record), encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise RunnerError(f"Could not write {path}: {exc}") from None
    return path
