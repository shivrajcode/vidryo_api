"""Shared helpers for the runner's own tests. No real network is used except
loopback servers started inside the test process."""

from __future__ import annotations

import json
from pathlib import Path

from tools.shared_test_runner.config import RunnerConfig
from tools.shared_test_runner.transport import HttpRequest, HttpResponse

BASE = "http://localhost:8000"


class FakeTransport:
    """Returns queued responses (or raises queued exceptions) and records requests."""

    def __init__(self, *responses):
        self.queue = list(responses)
        self.requests: list[HttpRequest] = []

    def __call__(self, request: HttpRequest) -> HttpResponse:
        self.requests.append(request)
        item = self.queue.pop(0) if len(self.queue) > 1 else self.queue[0]
        if isinstance(item, Exception):
            raise item
        return item


def ok(body=None, status=200, headers=None) -> HttpResponse:
    raw = json.dumps(body).encode() if not isinstance(body, (bytes, str)) else (
        body if isinstance(body, bytes) else body.encode()
    )
    return HttpResponse(status=status, headers=headers or {"content-type": "application/json"}, body=raw)


def make_config(tmp_path: Path, **overrides) -> RunnerConfig:
    values = dict(
        environment="local",
        base_url=BASE,
        suites_dir=tmp_path / "suites",
        results_dir=tmp_path / "results",
        run_by="tester",
        staging_approval=None,
        body_snippet_chars=300,
    )
    values.update(overrides)
    return RunnerConfig(**values)


def case_dict(**overrides) -> dict:
    base = {
        "id": "T-1",
        "module": "operations",
        "owner": "Anuj",
        "name": "sample case",
        "method": "GET",
        "endpoint": "/sample/thing",
        "expected_status": 200,
    }
    base.update(overrides)
    return base


def write_suite(path: Path, tests: list[dict], module: str = "operations") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"schema_version": 1, "module": module, "tests": tests}), encoding="utf-8"
    )
    return path
