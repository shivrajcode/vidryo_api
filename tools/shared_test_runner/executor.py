"""Execute test cases and assemble a run record."""

from __future__ import annotations

import json
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Mapping, Sequence

from . import __version__, assertions, safety
from .config import RunnerConfig
from .models import (
    BLOCKED,
    FAIL,
    PASS,
    CaseDefinition,
    CaseResult,
    RunRecord,
    SafetyError,
)
from .redaction import Redactor, secrets_from_env
from .transport import (
    HttpRequest,
    Transport,
    TransportConnectionError,
    TransportTimeout,
    urllib_transport,
)

_USER_AGENT = "vidyro-shared-test-runner/" + __version__


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"RUN-{stamp}-{uuid.uuid4().hex[:8]}"


def _ms(start: float, end: float) -> float:
    return round((end - start) * 1000, 2)


def describe_expected(case: CaseDefinition) -> str:
    codes = " or ".join(str(c) for c in case.expected_status)
    parts = [f"HTTP {codes}"] + [assertions.describe(a) for a in case.assertions]
    return "; ".join(parts)


def _snippet(text: str, limit: int) -> str:
    if limit <= 0:
        return "(body not recorded)"
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[:limit] + "...(truncated)"


def _referenced_env(case: CaseDefinition) -> list[str]:
    names = list(case.requires_env)
    if case.auth_env:
        names.append(case.auth_env)
    names.extend(safety.collect_placeholders([case.headers, case.params, case.body]))
    return list(dict.fromkeys(names))


def _result(
    case: CaseDefinition,
    run_id: str,
    started: str,
    t0: float,
    status: str,
    actual: str,
    error: str,
    redactor: Redactor,
    response_ms: float | None = None,
    http_status: int | None = None,
) -> CaseResult:
    return CaseResult(
        run_id=run_id,
        module=case.module,
        test_case_id=case.id,
        test_case_name=case.name,
        owner=case.owner,
        started_at=started,
        completed_at=utc_now(),
        duration_ms=_ms(t0, time.perf_counter()),
        status=status,
        actual_result=redactor.redact(actual),
        expected_result=describe_expected(case),
        error_details=redactor.redact(error),
        response_time_ms=response_ms,
        http_status=http_status,
        tags=list(case.tags),
    )


def execute_case(
    case: CaseDefinition,
    run_id: str,
    config: RunnerConfig,
    transport: Transport,
    env: Mapping[str, str],
    redactor: Redactor,
) -> CaseResult:
    """Run one case. Never raises: every outcome becomes PASS, FAIL or BLOCKED."""
    started, t0 = utc_now(), time.perf_counter()

    def done(status, actual, error="", response_ms=None, http_status=None):
        return _result(case, run_id, started, t0, status, actual, error, redactor, response_ms, http_status)

    try:
        if case.blocked_reason:
            return done(BLOCKED, "Not executed", f"Documented prerequisite: {case.blocked_reason}")

        names = _referenced_env(case)
        missing = [n for n in names if not env.get(n)]
        if missing:
            return done(
                BLOCKED,
                "Not executed",
                "Missing environment variable(s): " + ", ".join(missing),
            )
        values = {n: env[n] for n in names}
        redactor.add(*values.values())

        headers = {"Accept": "application/json", "User-Agent": _USER_AGENT}
        headers.update(safety.substitute(case.headers, values))
        params = safety.substitute(case.params, values)
        body = safety.substitute(case.body, values) if case.body is not None else None
        if case.auth_env:
            headers["Authorization"] = f"Bearer {values[case.auth_env]}"
        if any("\r" in str(v) or "\n" in str(v) for v in headers.values()):
            return done(BLOCKED, "Not executed", "A header value contains a line break (check the environment variables)")

        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            if not any(k.lower() == "content-type" for k in headers):
                headers["Content-Type"] = "application/json"

        try:
            url = safety.build_url(config.base_url, case.endpoint, params)
        except SafetyError as exc:
            return done(BLOCKED, "Not executed", f"Unsafe request definition: {exc}")

        request = HttpRequest(case.method, url, headers, data, case.timeout)
        t_req = time.perf_counter()
        try:
            response = transport(request)
        except TransportTimeout:
            elapsed = _ms(t_req, time.perf_counter())
            return done(
                FAIL,
                f"No response (timed out after {case.timeout:g}s)",
                f"Request timed out after {case.timeout:g}s",
                response_ms=elapsed,
            )
        except TransportConnectionError as exc:
            return done(
                BLOCKED,
                "No response (connection failed)",
                f"Target unreachable at {config.base_url}: {exc}. Is the server running?",
                response_ms=_ms(t_req, time.perf_counter()),
            )
        elapsed = _ms(t_req, time.perf_counter())

        text = response.body.decode("utf-8", errors="replace")
        view = assertions.ResponseView(response.status, response.headers, text, elapsed)
        failures: list[str] = []
        if response.status not in case.expected_status:
            expected = " or ".join(str(c) for c in case.expected_status)
            msg = f"Expected HTTP {expected}, got {response.status}"
            if response.status in (401, 403) and all(c < 400 for c in case.expected_status):
                msg += " (check the token and the role's permission)"
            failures.append(msg)
        for a in case.assertions:
            ok, message = assertions.evaluate(a, view)
            if not ok:
                failures.append(message)

        actual = (
            f"HTTP {response.status} in {elapsed:.1f} ms; body: "
            + _snippet(text, config.body_snippet_chars)
        )
        status = FAIL if failures else PASS
        return done(status, actual, "; ".join(failures), elapsed, response.status)
    except Exception as exc:  # a runner bug must never stop the remaining tests
        return done(FAIL, "Runner error", f"Unexpected runner error ({type(exc).__name__}): {exc}")


def summarise(results: Sequence[CaseResult], total_ms: float) -> dict:
    total = len(results)
    passed = sum(r.status == PASS for r in results)
    failed = sum(r.status == FAIL for r in results)
    blocked = sum(r.status == BLOCKED for r in results)
    executed = passed + failed
    times = [r.response_time_ms for r in results if r.response_time_ms is not None]
    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "blocked": blocked,
        "pass_percentage": round(100.0 * passed / total, 1) if total else 0.0,
        "pass_percentage_of_executed": round(100.0 * passed / executed, 1) if executed else 0.0,
        "total_execution_ms": total_ms,
        "avg_response_ms": round(sum(times) / len(times), 2) if times else None,
        "max_response_ms": max(times) if times else None,
    }


def run_cases(
    cases: Sequence[CaseDefinition],
    config: RunnerConfig,
    module: str,
    *,
    transport: Transport | None = None,
    env: Mapping[str, str] | None = None,
    run_by: str | None = None,
) -> RunRecord:
    """Execute ``cases`` sequentially (never in parallel) and return the run record."""
    transport = transport or urllib_transport
    env = os.environ if env is None else env
    redactor = Redactor(secrets_from_env(env))
    run_id = new_run_id()
    started, t0 = utc_now(), time.perf_counter()
    results = [execute_case(c, run_id, config, transport, env, redactor) for c in cases]
    total_ms = _ms(t0, time.perf_counter())
    return RunRecord(
        run_id=run_id,
        module=module,
        run_by=run_by or config.run_by,
        environment=config.environment,
        base_url=config.base_url,
        started_at=started,
        completed_at=utc_now(),
        total_duration_ms=total_ms,
        summary=summarise(results, total_ms),
        results=results,
        staging_approval=config.staging_approval,
        runner_version=__version__,
    )
