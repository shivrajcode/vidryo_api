"""Tests for /api/monitoring. The database is replaced by a small in-memory fake,
so these tests never contact Supabase and never need real keys."""

import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.main as main_module  # noqa: E402
from app.core.auth import User, get_current_user  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.monitoring import router as monitoring_router  # noqa: E402

SCHOOL_A = uuid4()
SCHOOL_B = uuid4()
NOW = datetime.now(timezone.utc)


def iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat()


def ai_row(school, status="success", tool="report_card_comment", inp=100, out=50, cost=0.01, latency=200, days_ago=1):
    return {
        "school_id": str(school), "tool_key": tool, "module": "ai_layer", "status": status,
        "input_tokens": inp, "output_tokens": out, "cost_usd": cost, "latency_ms": latency,
        "created_at": iso(days_ago),
    }


class FakeQuery:
    def __init__(self, rows):
        self.rows, self._count, self._range = list(rows), False, None
        self.selected = None

    def select(self, columns="*", count=None):
        self.selected, self._count = columns, bool(count)
        return self

    def eq(self, col, val):
        self.rows = [r for r in self.rows if str(r.get(col)) == str(val)]
        return self

    def gte(self, col, val):
        self.rows = [r for r in self.rows if r.get(col) >= val]
        return self

    def order(self, col, desc=False):
        self.rows.sort(key=lambda r: r.get(col), reverse=desc)
        return self

    def range(self, a, b):
        self._range = (a, b)
        return self

    def limit(self, n):
        self._range = (0, n - 1)
        return self

    async def execute(self):
        data = self.rows
        if self._range:
            data = data[self._range[0] : self._range[1] + 1]
        return SimpleNamespace(data=data, count=len(self.rows) if self._count else None)


class FakeSupabase:
    def __init__(self, tables):
        self.tables = tables
        self.requested_columns = []

    def table(self, name):
        if name not in self.tables:
            raise RuntimeError(f"relation {name} does not exist")
        q = FakeQuery(self.tables[name])
        original = q.select

        def select(columns="*", count=None):
            self.requested_columns.append((name, columns))
            return original(columns, count)

        q.select = select
        return q


def make_user(role="school_admin", school=SCHOOL_A):
    return User(id=uuid4(), school_id=None if role == "super_admin" else school, role=role,
                full_name="Test", preferred_language="en")


@pytest.fixture
def setup(monkeypatch):
    state = {"db": FakeSupabase({"test_cases": [], "test_runs": [], "perf_measurements": [], "ai_requests": []})}

    async def noop():
        return None

    monkeypatch.setattr(main_module, "init_supabase", noop)
    monkeypatch.setattr(monitoring_router, "get_supabase", lambda: state["db"])

    def as_user(user):
        app.dependency_overrides[get_current_user] = lambda: user

    yield state, as_user
    app.dependency_overrides.clear()


@pytest.fixture
def client(setup):
    with TestClient(app) as c:
        yield c


# 1 - authentication
def test_requires_token(client):
    for path in ["/api/monitoring/", "/api/monitoring/status", "/api/monitoring/ai-usage/summary",
                 "/api/monitoring/ai-usage/by-tool", "/api/monitoring/ai-usage/monthly"]:
        assert client.get(path).status_code == 401, path


# 2 - module info keeps working for any logged-in role
def test_module_info_any_role(setup, client):
    _, as_user = setup
    as_user(make_user("teacher"))
    r = client.get("/api/monitoring/")
    assert r.status_code == 200 and r.json()["module"] == "monitoring" and r.json()["you"] == "teacher"


# 3 - unauthorized role
@pytest.mark.parametrize("role", ["teacher", "staff", "accountant", "parent", "student"])
def test_non_admin_roles_forbidden(setup, client, role):
    _, as_user = setup
    as_user(make_user(role))
    assert client.get("/api/monitoring/status").status_code == 403
    assert client.get("/api/monitoring/ai-usage/summary").status_code == 403


# 4 - status when everything exists (empty AI table gives a helpful note)
def test_status_ok_and_empty_note(setup, client):
    _, as_user = setup
    as_user(make_user())
    body = client.get("/api/monitoring/status").json()
    assert body["status"] == "ok"
    ai = next(t for t in body["tables"] if t["table"] == "ai_requests")
    assert ai["row_count"] == 0 and "No AI requests" in ai["note"]


# 5 - status when a migration is missing
def test_status_degraded_when_table_missing(setup, client):
    state, as_user = setup
    del state["db"].tables["perf_measurements"]
    as_user(make_user())
    body = client.get("/api/monitoring/status").json()
    assert body["status"] == "degraded"
    missing = next(t for t in body["tables"] if t["table"] == "perf_measurements")
    assert missing["ready"] is False and missing["row_count"] is None


# 6 - empty summary is all zeros, latency is None (not invented)
def test_summary_empty(setup, client):
    _, as_user = setup
    as_user(make_user())
    b = client.get("/api/monitoring/ai-usage/summary").json()
    assert b["total_requests"] == 0 and b["total_cost_usd"] == 0 and b["avg_latency_ms"] is None
    assert b["school_id"] == str(SCHOOL_A)


# 7 - summary numbers are computed correctly
def test_summary_numbers(setup, client):
    state, as_user = setup
    state["db"].tables["ai_requests"] = [
        ai_row(SCHOOL_A, "success", inp=100, out=50, cost=0.010, latency=200),
        ai_row(SCHOOL_A, "success", inp=200, out=100, cost=0.020, latency=400),
        ai_row(SCHOOL_A, "error", inp=10, out=0, cost=0.001, latency=None),
        ai_row(SCHOOL_A, "blocked_limit", inp=0, out=0, cost=0, latency=None),
    ]
    as_user(make_user())
    b = client.get("/api/monitoring/ai-usage/summary").json()
    assert (b["total_requests"], b["successful_requests"], b["failed_requests"], b["blocked_requests"]) == (4, 2, 1, 1)
    assert (b["input_tokens"], b["output_tokens"]) == (310, 150)
    assert b["total_cost_usd"] == pytest.approx(0.031)
    assert b["avg_latency_ms"] == 300.0 and b["latency_samples"] == 2


# 8 - school isolation
def test_school_isolation(setup, client):
    state, as_user = setup
    state["db"].tables["ai_requests"] = [ai_row(SCHOOL_A), ai_row(SCHOOL_B), ai_row(SCHOOL_B)]
    as_user(make_user("school_admin", SCHOOL_A))
    assert client.get("/api/monitoring/ai-usage/summary").json()["total_requests"] == 1
    assert client.get("/api/monitoring/ai-usage/by-tool").json()["items"][0]["requests"] == 1
    assert sum(m["requests"] for m in client.get("/api/monitoring/ai-usage/monthly").json()["items"]) == 1


# 9 - a school admin cannot ask for another school
def test_other_school_refused(setup, client):
    _, as_user = setup
    as_user(make_user("school_admin", SCHOOL_A))
    assert client.get(f"/api/monitoring/ai-usage/summary?school_id={SCHOOL_B}").status_code == 403
    assert client.get(f"/api/monitoring/ai-usage/summary?school_id={SCHOOL_A}").status_code == 200


# 10 - super_admin sees all schools, or one when asked
def test_super_admin_scope(setup, client):
    state, as_user = setup
    state["db"].tables["ai_requests"] = [ai_row(SCHOOL_A), ai_row(SCHOOL_B), ai_row(SCHOOL_B)]
    as_user(make_user("super_admin"))
    assert client.get("/api/monitoring/ai-usage/summary").json()["total_requests"] == 3
    assert client.get(f"/api/monitoring/ai-usage/summary?school_id={SCHOOL_B}").json()["total_requests"] == 2


# 11 - invalid parameters
@pytest.mark.parametrize("query", ["days=0", "days=366", "days=abc", "school_id=not-a-uuid"])
def test_invalid_summary_params(setup, client, query):
    _, as_user = setup
    as_user(make_user())
    assert client.get(f"/api/monitoring/ai-usage/summary?{query}").status_code == 422


def test_invalid_months(setup, client):
    _, as_user = setup
    as_user(make_user())
    assert client.get("/api/monitoring/ai-usage/monthly?months=13").status_code == 422


# 12 - grouping by tool
def test_by_tool(setup, client):
    state, as_user = setup
    state["db"].tables["ai_requests"] = [
        ai_row(SCHOOL_A, tool="a", latency=100), ai_row(SCHOOL_A, tool="a", status="error", latency=300),
        ai_row(SCHOOL_A, tool="b"),
    ]
    as_user(make_user())
    items = client.get("/api/monitoring/ai-usage/by-tool").json()["items"]
    assert [i["tool_key"] for i in items] == ["a", "b"]
    assert items[0]["requests"] == 2 and items[0]["failed_requests"] == 1 and items[0]["avg_latency_ms"] == 200.0


# 13 - monthly trend only includes the asked months
def test_monthly_window(setup, client):
    state, as_user = setup
    state["db"].tables["ai_requests"] = [ai_row(SCHOOL_A, days_ago=1), ai_row(SCHOOL_A, days_ago=200)]
    as_user(make_user())
    items = client.get("/api/monitoring/ai-usage/monthly?months=2").json()["items"]
    assert sum(i["requests"] for i in items) == 1
    assert items == sorted(items, key=lambda i: i["month"])


# 14 - database failure gives a clean 503 with no internal details
def test_database_error_is_503(setup, client):
    state, as_user = setup
    del state["db"].tables["ai_requests"]
    as_user(make_user())
    r = client.get("/api/monitoring/ai-usage/summary")
    assert r.status_code == 503
    assert "relation" not in r.text and "ai_requests" not in r.text


# 15 - privacy: text columns are never requested from ai_requests
def test_private_columns_never_selected(setup, client):
    state, as_user = setup
    as_user(make_user())
    client.get("/api/monitoring/ai-usage/summary")
    cols = " ".join(c for t, c in state["db"].requested_columns if t == "ai_requests")
    for forbidden in ("request_summary", "result_summary", "error_message", "user_id", "*"):
        assert forbidden not in cols


# 16 - more than one page of rows is read completely
def test_pagination_reads_all_rows(setup, client):
    state, as_user = setup
    state["db"].tables["ai_requests"] = [ai_row(SCHOOL_A, days_ago=1 + (i % 5) / 10) for i in range(2500)]
    as_user(make_user())
    b = client.get("/api/monitoring/ai-usage/summary").json()
    assert b["total_requests"] == 2500 and b["truncated"] is False
