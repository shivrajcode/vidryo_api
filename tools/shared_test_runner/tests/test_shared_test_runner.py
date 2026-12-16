"""Automated tests for the shared test runner.

Numbered tests 1-14 map to the required scenarios in the task brief. HTTP is
mocked with FakeTransport; the few tests that use a real socket only talk to a
loopback server started inside the test process.
"""

from __future__ import annotations

import csv
import io
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tools.shared_test_runner import cli, reports, safety
from tools.shared_test_runner.config import DEFAULT_SUITES_DIR, load_config
from tools.shared_test_runner.executor import new_run_id, run_cases
from tools.shared_test_runner.models import (
    BLOCKED,
    FAIL,
    PASS,
    ConfigError,
    SafetyError,
    StorageError,
    SuiteError,
)
from tools.shared_test_runner.storage import RunStore
from tools.shared_test_runner.suite_loader import (
    MODULES,
    load_module_suite,
    load_suite_file,
    parse_case,
    resolve_module,
    select_cases,
)
from tools.shared_test_runner.transport import (
    HttpRequest,
    TransportConnectionError,
    TransportTimeout,
    urllib_transport,
)

from .helpers import BASE, FakeTransport, case_dict, make_config, ok, write_suite

BUNDLED_SUITES = DEFAULT_SUITES_DIR


def run_one(tmp_path, transport, env=None, **case_overrides):
    case, errors = parse_case(case_dict(**case_overrides), "operations")
    assert not errors, errors
    record = run_cases([case], make_config(tmp_path), "operations", transport=transport, env=env or {})
    return record, record.results[0]


# ------------------------------------------------------------ 1. suite loading


def test_01_valid_suite_loads(tmp_path):
    path = write_suite(
        tmp_path / "operations.json",
        [case_dict(headers={"X-Test": "1"}, query={"a": 1}, tags=["smoke"], timeout=5,
                   assertions=[{"type": "json_equals", "path": "a", "value": 1}])],
    )
    suite = load_suite_file(path)
    assert suite.module == "operations"
    assert suite.cases[0].tags == ("smoke",)
    assert suite.cases[0].timeout == 5.0


def test_01_bundled_suites_all_load():
    for module in MODULES:
        suite = load_module_suite(module, BUNDLED_SUITES)
        assert suite.module == module and suite.cases


# --------------------------------------------------------- 2. invalid JSON


def test_02_invalid_json_gives_clear_error(tmp_path):
    bad = tmp_path / "operations.json"
    bad.write_text('{"module": "operations", "tests": [ {oops} ]}', encoding="utf-8")
    with pytest.raises(SuiteError, match="not valid JSON.*line 1"):
        load_suite_file(bad)


def test_02_missing_file_and_bad_structure(tmp_path):
    with pytest.raises(SuiteError, match="not found"):
        load_suite_file(tmp_path / "nope.json")
    path = tmp_path / "s.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(SuiteError, match="top level"):
        load_suite_file(path)


@pytest.mark.parametrize(
    "overrides, fragment",
    [
        ({"code": "__import__('os').system('x')"}, "unknown field 'code'"),
        ({"method": "PATCH"}, "method must be one of"),
        ({"endpoint": "http://evil.example/x"}, "full URL"),
        ({"endpoint": "//evil.example/x"}, "must not start with"),
        ({"endpoint": "/a/../b"}, "'..'"),
        ({"endpoint": "/a?x=1"}, "query"),
        ({"expected_status": 99}, "expected_status"),
        ({"timeout": 0}, "timeout"),
        ({"timeout": 9999}, "timeout"),
        ({"method": "GET", "body": {"a": 1}}, "cannot have a body"),
        ({"assertions": [{"type": "run_python", "value": "1"}]}, "unknown assertion type"),
        ({"assertions": [{"type": "body_regex", "pattern": "("}]}, "invalid regular expression"),
        ({"auth_env": "SUPABASE_SECRET_KEY"}, "not allowed"),
        ({"headers": {"X": "${HOME}"}}, "not allowed"),
        ({"headers": {"Authorization": "Bearer abc"}}, "environment variable"),
        ({"headers": {"X-Note": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc"}}, "hardcoded credential"),
        ({"headers": {"Host": "evil.example"}}, "may not be set"),
        ({"id": "has space"}, "id must be"),
    ],
)
def test_02_unsafe_or_invalid_cases_are_rejected(overrides, fragment):
    case, errors = parse_case(case_dict(**overrides), "operations")
    assert case is None
    assert any(fragment in e for e in errors), errors


def test_02_duplicate_ids_and_module_mismatch(tmp_path):
    path = write_suite(tmp_path / "o.json", [case_dict(), case_dict(), case_dict(id="T-2", module="assistant")])
    with pytest.raises(SuiteError) as exc:
        load_suite_file(path)
    text = str(exc.value)
    assert "duplicate id" in text and "does not match the suite's module" in text


# ------------------------------------------------------ 3. module selection


@pytest.mark.parametrize(
    "text, expected",
    [("AI Layer", "ai_layer"), ("ai-layer", "ai_layer"), ("Assistant", "assistant"),
     ("OPERATIONS", "operations"), ("Finance & HR", "finance_hr"), ("finance-hr", "finance_hr"),
     ("finance_hr", "finance_hr"), ("Monitoring", "monitoring")],
)
def test_03_module_names_resolve(text, expected):
    assert resolve_module(text) == expected


def test_03_unknown_module_and_selection_filters(tmp_path):
    with pytest.raises(SuiteError, match="Unknown module"):
        resolve_module("payroll")
    suite = load_module_suite("Monitoring", BUNDLED_SUITES)
    assert {c.module for c in suite.cases} == {"monitoring"}
    assert [c.id for c in select_cases(suite.cases, ids=["MON-001"])] == ["MON-001"]
    assert all("auth" in c.tags for c in select_cases(suite.cases, tags=["auth"]))
    with pytest.raises(SuiteError, match="Unknown test id"):
        select_cases(suite.cases, ids=["NOPE"])


def test_03_interactive_menu():
    lines = []
    assert cli.choose_module(lambda _: "4", lines.append) == "finance_hr"
    assert cli.choose_module(lambda _: "AI Layer", lines.append) == "ai_layer"
    with pytest.raises(SuiteError):
        cli.choose_module(lambda _: "zzz", lines.append)


# ----------------------------------------------------- 4. successful response


def test_04_successful_response_passes(tmp_path):
    transport = FakeTransport(ok({"status": "ok", "items": [{"id": 1}]}, headers={"x-a": "b"}))
    _, r = run_one(
        tmp_path, transport,
        assertions=[
            {"type": "json_equals", "path": "status", "value": "ok"},
            {"type": "json_exists", "path": "items[0].id"},
            {"type": "json_type", "path": "items", "value": "array"},
            {"type": "header_equals", "name": "X-A", "value": "b"},
        ],
    )
    assert r.status == PASS
    assert r.http_status == 200 and r.error_details == ""
    assert r.response_time_ms is not None and r.duration_ms >= r.response_time_ms
    assert transport.requests[0].url == BASE + "/sample/thing"


def test_04_post_put_delete_send_json_query_and_headers(tmp_path):
    for method in ("POST", "PUT", "DELETE"):
        transport = FakeTransport(ok({"done": True}))
        _, r = run_one(
            tmp_path, transport, method=method, body={"name": "x"}, query={"page": 2, "flag": True},
            headers={"X-Trace": "abc"},
        )
        req = transport.requests[0]
        assert r.status == PASS
        assert req.method == method
        assert json.loads(req.body) == {"name": "x"}
        assert req.url.endswith("/sample/thing?page=2&flag=true")
        assert req.headers["X-Trace"] == "abc" and req.headers["Content-Type"] == "application/json"


# ------------------------------------------------ 5. incorrect expected status


def test_05_wrong_status_fails_with_reason(tmp_path):
    _, r = run_one(tmp_path, FakeTransport(ok({}, status=404)), expected_status=200)
    assert r.status == FAIL
    assert "Expected HTTP 200, got 404" in r.error_details


def test_05_multiple_expected_statuses_and_auth_hint(tmp_path):
    _, r = run_one(tmp_path, FakeTransport(ok({}, status=201)), expected_status=[200, 201])
    assert r.status == PASS
    _, r = run_one(tmp_path, FakeTransport(ok({}, status=401)), expected_status=200)
    assert r.status == FAIL and "check the token" in r.error_details


# ------------------------------------------ 6. response-body assertion failure


def test_06_body_assertion_failure(tmp_path):
    _, r = run_one(
        tmp_path, FakeTransport(ok({"status": "error"})),
        assertions=[{"type": "json_equals", "path": "status", "value": "ok"},
                    {"type": "body_contains", "value": "missing-text"}],
    )
    assert r.status == FAIL
    assert "status is 'error', expected 'ok'" in r.error_details
    assert "body does not contain 'missing-text'" in r.error_details  # every failure reported


def test_06_non_json_body_and_missing_path_fail_cleanly(tmp_path):
    _, r = run_one(tmp_path, FakeTransport(ok("<html>hi</html>")),
                   assertions=[{"type": "json_exists", "path": "a"}])
    assert r.status == FAIL and "not valid JSON" in r.error_details
    _, r = run_one(tmp_path, FakeTransport(ok({"a": 1})),
                   assertions=[{"type": "json_exists", "path": "b"}, {"type": "json_gt", "path": "a", "value": 5}])
    assert r.status == FAIL and "b not found" in r.error_details and "expected > 5" in r.error_details


def test_06_bool_is_not_equal_to_int(tmp_path):
    _, r = run_one(tmp_path, FakeTransport(ok({"flag": True})),
                   assertions=[{"type": "json_equals", "path": "flag", "value": 1}])
    assert r.status == FAIL


# ------------------------------------------------------------- 7. timeout


def test_07_timeout_is_fail_and_run_continues(tmp_path):
    transport = FakeTransport(TransportTimeout("slow"), ok({"ok": True}))
    cases = [parse_case(case_dict(id=f"T-{i}", timeout=3), "operations")[0] for i in (1, 2)]
    record = run_cases(cases, make_config(tmp_path), "operations", transport=transport, env={})
    first, second = record.results
    assert first.status == FAIL and "timed out after 3s" in first.error_details
    assert second.status == PASS  # the remaining test still executed
    assert transport.requests[0].timeout == 3.0


# ------------------------------------------------------ 8. connection failure


def test_08_connection_failure_is_blocked_with_reason(tmp_path):
    _, r = run_one(tmp_path, FakeTransport(TransportConnectionError("ConnectionRefusedError: refused")))
    assert r.status == BLOCKED
    assert "Target unreachable" in r.error_details and "Is the server running?" in r.error_details
    assert r.actual_result == "No response (connection failed)"


def test_08_unexpected_runner_error_never_stops_the_run(tmp_path):
    _, r = run_one(tmp_path, FakeTransport(RuntimeError("boom")))
    assert r.status == FAIL and "Unexpected runner error (RuntimeError)" in r.error_details


# ----------------------------------------------------------- 9. BLOCKED


def test_09_blocked_reason_sends_no_request(tmp_path):
    transport = FakeTransport(ok({}))
    _, r = run_one(tmp_path, transport, blocked_reason="Endpoint not merged yet")
    assert r.status == BLOCKED
    assert "Endpoint not merged yet" in r.error_details
    assert transport.requests == []


def test_09_missing_token_or_env_is_blocked_not_failed(tmp_path):
    transport = FakeTransport(ok({}))
    _, r = run_one(tmp_path, transport, auth_env="VIDYRO_TEST_TOKEN",
                   headers={"X-K": "${VIDYRO_TEST_OTHER}"})
    assert r.status == BLOCKED
    assert "VIDYRO_TEST_TOKEN" in r.error_details and "VIDYRO_TEST_OTHER" in r.error_details
    assert transport.requests == []


def test_09_sample_suites_report_blocked(tmp_path):
    suite = load_module_suite("ai_layer", BUNDLED_SUITES)
    record = run_cases(suite.cases, make_config(tmp_path), "ai_layer", transport=FakeTransport(ok({})), env={})
    assert [r.status for r in record.results] == [BLOCKED]


# ------------------------------------------------------------ 10. run ids


def test_10_run_ids_are_unique_and_well_formed():
    ids = {new_run_id() for _ in range(2000)}
    assert len(ids) == 2000
    assert all(i.startswith("RUN-") and len(i) == len("RUN-20261215-030351-cffa9632") for i in ids)


def test_10_each_run_gets_its_own_id_and_results_carry_it(tmp_path):
    case = parse_case(case_dict(), "operations")[0]
    r1 = run_cases([case], make_config(tmp_path), "operations", transport=FakeTransport(ok({})), env={})
    r2 = run_cases([case], make_config(tmp_path), "operations", transport=FakeTransport(ok({})), env={})
    assert r1.run_id != r2.run_id
    assert all(r.run_id == r1.run_id for r in r1.results)


def test_10_record_has_every_required_field(tmp_path):
    record, r = run_one(tmp_path, FakeTransport(ok({})))
    for name in ("run_id", "module", "test_case_id", "test_case_name", "owner", "started_at",
                 "completed_at", "duration_ms", "status", "actual_result", "expected_result", "error_details"):
        assert getattr(r, name) is not None
    assert r.owner == "Anuj" and r.test_case_name == "sample case"
    s = record.summary
    assert (s["total"], s["passed"], s["failed"], s["blocked"]) == (1, 1, 0, 0)


def test_summary_math(tmp_path):
    cases = [parse_case(case_dict(id=f"T-{i}"), "operations")[0] for i in range(4)]
    cases[3] = parse_case(case_dict(id="T-3", blocked_reason="later"), "operations")[0]
    transport = FakeTransport(ok({}), ok({}, status=500), ok({}))
    record = run_cases(cases, make_config(tmp_path), "operations", transport=transport, env={})
    s = record.summary
    assert (s["total"], s["passed"], s["failed"], s["blocked"]) == (4, 2, 1, 1)
    assert s["pass_percentage"] == 50.0 and s["pass_percentage_of_executed"] == 66.7
    assert s["total_execution_ms"] == record.total_duration_ms
    assert "Pass percentage     : 50.0%" in reports.format_summary(record)


# ------------------------------------------------------- 11. JSON export


def test_11_json_export(tmp_path):
    record, _ = run_one(tmp_path, FakeTransport(ok({"status": "ok"})))
    out = reports.write_export(record, "json", tmp_path / "out" / "run.json")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["run_id"] == record.run_id
    assert data["summary"]["total"] == 1
    assert data["results"][0]["test_case_id"] == "T-1" and data["results"][0]["status"] == PASS


# -------------------------------------------------------- 12. CSV export


def test_12_csv_export(tmp_path):
    record, _ = run_one(tmp_path, FakeTransport(ok("=SUM(1,1)")), name="Nepali नमस्ते")
    out = reports.write_export(record, "csv", tmp_path / "run.csv")
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM so Excel reads UTF-8
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert tuple(rows[0].keys()) == reports.CSV_COLUMNS
    assert len(rows) == 1 and rows[0]["status"] == PASS and rows[0]["run_id"] == record.run_id
    assert rows[0]["test_case_name"] == "Nepali नमस्ते"
    assert rows[0]["actual_result"].startswith("HTTP 200")  # not a formula
    assert reports._csv_cell("=1+1") == "'=1+1"


def test_export_rejects_unknown_format(tmp_path):
    record, _ = run_one(tmp_path, FakeTransport(ok({})))
    with pytest.raises(Exception, match="json' or 'csv"):
        reports.write_export(record, "xml", tmp_path / "x")


# ---------------------------------------------------------- 13. history


def test_13_run_history(tmp_path):
    store = RunStore(tmp_path / "results")
    assert store.list_runs() == []
    saved = []
    for module in ("operations", "operations", "assistant"):
        case = parse_case(case_dict(module=module), module)[0]
        record = run_cases([case], make_config(tmp_path), module, transport=FakeTransport(ok({})), env={})
        store.save(record)
        saved.append(record)
        time.sleep(0.01)

    runs = store.list_runs()
    assert [r.run_id for r in runs] == [r.run_id for r in reversed(saved)]  # newest first
    assert len(store.list_runs(module="operations")) == 2
    assert len(store.list_runs(limit=1)) == 1

    fetched = store.get(saved[0].run_id)
    assert fetched.results[0].test_case_id == "T-1" and fetched.summary == saved[0].summary
    with pytest.raises(StorageError, match="already exists"):
        store.save(saved[0])
    assert "RUN-" in reports.format_history(runs)


def test_13_history_edge_cases(tmp_path):
    store = RunStore(tmp_path / "results")
    record, _ = run_one(tmp_path, FakeTransport(ok({})))
    store.save(record)
    (store.runs_dir / "RUN-20200101-000000-deadbeef.json").write_text("{not json", encoding="utf-8")
    assert len(store.list_runs()) == 1 and store.skipped == ["RUN-20200101-000000-deadbeef.json"]
    for bad in ("../../etc/passwd", "RUN-", "", "x" * 40, "RUN-99999999-999999-zzzzzzzz"):
        with pytest.raises(StorageError):
            store.get(bad)
    assert store.get(record.run_id).run_id == record.run_id
    assert store.resolve_id(record.run_id[:21]) == record.run_id  # unique prefix works


# -------------------------------------------- 14. production URL protection


@pytest.mark.parametrize(
    "url",
    [
        "https://www.vidyro.com", "https://api.example.com", "http://192.168.1.10:8000",
        "http://localhost.evil.com", "http://evil.com/localhost", "http://user:pw@localhost:8000",
        "ftp://localhost", "localhost:8000", "http://localhost:8000/api", "http://localhost:99999",
        "https://uyneqeqaerepffmnfizh.supabase.co",
    ],
)
def test_14_local_mode_refuses_non_localhost(url):
    with pytest.raises(SafetyError):
        load_config({"VIDYRO_TEST_BASE_URL": url})


def test_14_defaults_to_localhost_and_accepts_loopbacks():
    assert load_config({}).base_url == "http://localhost:8000"
    for url in ("http://127.0.0.1:9000", "http://[::1]:8000", "https://localhost"):
        assert load_config({"VIDYRO_TEST_BASE_URL": url}).environment == "local"


def test_14_production_environment_values_refused():
    with pytest.raises(SafetyError, match="production"):
        load_config({"VIDYRO_TEST_ENV": "production"})
    with pytest.raises(SafetyError, match="APP_ENV"):
        load_config({"APP_ENV": "production"})


STAGING = {
    "VIDYRO_TEST_ENV": "staging",
    "VIDYRO_TEST_BASE_URL": "https://api.staging.example.org",
    "VIDYRO_TEST_STAGING_HOST": "api.staging.example.org",
    "VIDYRO_TEST_STAGING_APPROVAL": "Approved by team lead, msg 2026-12-15",
}


def test_14_staging_needs_every_condition():
    cfg = load_config(STAGING)
    assert cfg.environment == "staging" and cfg.staging_approval.startswith("Approved")
    for drop in ("VIDYRO_TEST_STAGING_HOST", "VIDYRO_TEST_STAGING_APPROVAL"):
        env = {k: v for k, v in STAGING.items() if k != drop}
        with pytest.raises(SafetyError):
            load_config(env)
    with pytest.raises(SafetyError, match="https"):
        load_config({**STAGING, "VIDYRO_TEST_BASE_URL": "http://api.staging.example.org"})
    with pytest.raises(SafetyError, match="exactly"):
        load_config({**STAGING, "VIDYRO_TEST_STAGING_HOST": "other.staging.example.org"})
    with pytest.raises(SafetyError, match="non-production"):
        load_config({**STAGING, "VIDYRO_TEST_BASE_URL": "https://api.example.org",
                     "VIDYRO_TEST_STAGING_HOST": "api.example.org"})
    with pytest.raises(SafetyError, match="PRODUCTION_HOSTS"):
        load_config({**STAGING, "VIDYRO_TEST_PRODUCTION_HOSTS": "example.org"})
    with pytest.raises(SafetyError):
        load_config({**STAGING, "VIDYRO_TEST_BASE_URL": "https://x.staging.supabase.co",
                     "VIDYRO_TEST_STAGING_HOST": "x.staging.supabase.co"})


def test_14_requests_cannot_leave_base_url():
    assert safety.build_url(BASE, "/api/x", {"q": "a b"}) == BASE + "/api/x?q=a+b"
    for endpoint in ("http://evil.example/", "//evil.example/", "/a/../../b", "/x\\y", "evil", "/%2e%2e/b", "/ok/%2E%2E/b"):
        with pytest.raises(SafetyError):
            safety.build_url(BASE, endpoint)


def test_14_runner_never_sends_when_definition_is_unsafe(tmp_path):
    from tools.shared_test_runner.models import CaseDefinition

    case = CaseDefinition(id="X", module="operations", owner="o", name="n", method="GET",
                          endpoint="http://evil.example/", expected_status=(200,))
    transport = FakeTransport(ok({}))
    record = run_cases([case], make_config(tmp_path), "operations", transport=transport, env={})
    assert record.results[0].status == BLOCKED and transport.requests == []


# -------------------------------------------------- secrets never leak


def test_tokens_never_appear_in_results_or_exports(tmp_path):
    token = "tok-SuperSecretValue-1234567890"
    env = {"VIDYRO_TEST_TOKEN": token, "VIDYRO_TEST_OTHER": "another-secret-value"}
    echo = ok({"echo": f"Bearer {token}", "other": "another-secret-value", "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig12345"})
    transport = FakeTransport(echo)
    record, r = run_one(tmp_path, transport, env=env, auth_env="VIDYRO_TEST_TOKEN",
                        headers={"X-K": "${VIDYRO_TEST_OTHER}"})
    assert transport.requests[0].headers["Authorization"] == f"Bearer {token}"  # really sent
    store = RunStore(tmp_path / "results")
    path = store.save(record)
    exported = [reports.to_json(record), reports.to_csv(record), reports.format_summary(record),
                reports.format_result_details(record), path.read_text(encoding="utf-8")]
    for text in exported:
        assert token not in text and "another-secret-value" not in text and "eyJhbGci" not in text
    assert "REDACTED" in r.actual_result


def test_body_snippet_can_be_disabled(tmp_path):
    case = parse_case(case_dict(), "operations")[0]
    cfg = make_config(tmp_path, body_snippet_chars=0)
    record = run_cases([case], cfg, "operations", transport=FakeTransport(ok({"student": "Name"})), env={})
    assert "Name" not in record.results[0].actual_result
    with pytest.raises(ConfigError):
        load_config({"VIDYRO_TEST_BODY_SNIPPET_CHARS": "99999"})


# ------------------------------------------------ CLI (mocked transport)


def test_cli_run_history_show_export_roundtrip(tmp_path, capsys):
    suites = tmp_path / "s"
    write_suite(suites / "operations.json", [case_dict(id="A"), case_dict(id="B", expected_status=500)])
    env = {"VIDYRO_TEST_RESULTS_DIR": str(tmp_path / "res")}
    lines: list[str] = []

    def invoke(*argv):
        lines.clear()
        code = cli.main(list(argv), env=env, transport=FakeTransport(ok({})), out=lines.append)
        return code, "\n".join(lines)

    code, text = invoke("run", "--suite-file", str(suites / "operations.json"), "--run-by", "Anuj",
                        "--export-json", str(tmp_path / "e.json"), "--export-csv", str(tmp_path / "e.csv"))
    assert code == cli.EXIT_FAILED  # B failed, A still ran
    assert "PASS" in text and "FAIL" in text and "Saved run to" in text
    run_id = text.split("Run ID      : ")[1].split()[0]

    code, text = invoke("history")
    assert code == 0 and run_id in text
    code, text = invoke("show", run_id, "--status", "FAIL")
    assert code == 0 and "Expected HTTP 500, got 200" in text and "[PASS]" not in text
    code, text = invoke("export", run_id, "-f", "csv", "-o", str(tmp_path / "again.csv"))
    assert code == 0 and (tmp_path / "again.csv").exists()
    assert (tmp_path / "e.json").exists() and (tmp_path / "e.csv").exists()


def test_cli_errors_exit_3_and_never_traceback(tmp_path, capsys):
    env = {"VIDYRO_TEST_BASE_URL": "https://www.example.com"}
    assert cli.main(["list-modules"], env=env) == cli.EXIT_ERROR
    assert "ERROR" in capsys.readouterr().err
    assert cli.main(["run", "-m", "nonsense"], env={}) == cli.EXIT_ERROR
    assert cli.main(["show", "RUN-20200101-000000-deadbeef"], env={"VIDYRO_TEST_RESULTS_DIR": str(tmp_path)}) == cli.EXIT_ERROR


def test_cli_validate_reports_bad_suite(tmp_path):
    path = write_suite(tmp_path / "bad.json", [case_dict(method="TRACE")])
    lines: list[str] = []
    assert cli.main(["validate", "--suite-file", str(path)], env={}, out=lines.append) == cli.EXIT_ERROR
    assert any("method must be one of" in l for l in lines)


def test_cli_check_config_hides_values(tmp_path):
    lines: list[str] = []
    env = {"VIDYRO_TEST_TOKEN": "supersecretvalue123"}
    cli.main(["check-config"], env=env, out=lines.append)
    text = "\n".join(lines)
    assert "VIDYRO_TEST_TOKEN" in text and "supersecretvalue123" not in text


# ------------------------------- real urllib transport, loopback server only


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence
        pass

    def do_GET(self):
        if self.path.startswith("/slow"):
            time.sleep(1.5)
        if self.path.startswith("/redirect"):
            self.send_response(302)
            self.send_header("Location", "http://example.invalid/stolen")
            self.end_headers()
            return
        body = json.dumps({"path": self.path, "auth": self.headers.get("Authorization")}).encode()
        self.send_response(404 if self.path.startswith("/missing") else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture()
def loopback():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _req(url, timeout=3.0):
    return HttpRequest("GET", url, {"Authorization": "Bearer abc"}, None, timeout)


def test_real_transport_success_and_error_statuses(loopback):
    r = urllib_transport(_req(loopback + "/hello"))
    assert r.status == 200 and json.loads(r.body)["auth"] == "Bearer abc"
    assert urllib_transport(_req(loopback + "/missing")).status == 404  # HTTP errors are responses


def test_real_transport_timeout(loopback):
    started = time.monotonic()
    with pytest.raises(TransportTimeout):
        urllib_transport(_req(loopback + "/slow", timeout=0.3))
    assert time.monotonic() - started < 1.4


def test_real_transport_connection_refused():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(TransportConnectionError):
        urllib_transport(_req(f"http://127.0.0.1:{port}/x"))


def test_real_transport_does_not_follow_redirects(loopback):
    r = urllib_transport(_req(loopback + "/redirect"))
    assert r.status == 302 and r.headers["location"].startswith("http://example.invalid")
