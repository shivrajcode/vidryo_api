"""Plain data models and exceptions shared by every runner component."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PASS = "PASS"
FAIL = "FAIL"
BLOCKED = "BLOCKED"
STATUSES = (PASS, FAIL, BLOCKED)

SUPPORTED_METHODS = ("GET", "POST", "PUT", "DELETE")
METHODS_WITH_BODY = ("POST", "PUT", "DELETE")

DEFAULT_TIMEOUT = 10.0
MAX_TIMEOUT = 60.0

SCHEMA_VERSION = 1


class RunnerError(Exception):
    """Base class for every expected runner error."""


class SuiteError(RunnerError):
    """A test-suite file is missing, unreadable or invalid."""

    def __init__(self, message: str, errors: list[str] | None = None):
        self.errors = errors or []
        full = message
        if self.errors:
            full += "\n" + "\n".join(f"  - {e}" for e in self.errors)
        super().__init__(full)


class SafetyError(RunnerError):
    """A URL, endpoint, header or environment reference breaks a safety rule."""


class ConfigError(RunnerError):
    """Runner configuration (environment variables) is invalid."""


class StorageError(RunnerError):
    """Run history could not be read or written."""


@dataclass(frozen=True)
class CaseDefinition:
    """One test case exactly as validated from a suite file."""

    id: str
    module: str
    owner: str
    name: str
    method: str
    endpoint: str
    expected_status: tuple[int, ...]
    description: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)
    body: Any = None
    assertions: tuple[dict, ...] = ()
    timeout: float = DEFAULT_TIMEOUT
    tags: tuple[str, ...] = ()
    auth_env: str | None = None
    requires_env: tuple[str, ...] = ()
    blocked_reason: str | None = None
    role: str | None = None
    language: str | None = None


@dataclass
class CaseResult:
    run_id: str
    module: str
    test_case_id: str
    test_case_name: str
    owner: str
    started_at: str
    completed_at: str
    duration_ms: float
    status: str
    actual_result: str
    expected_result: str
    error_details: str
    response_time_ms: float | None = None
    http_status: int | None = None
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RunRecord:
    run_id: str
    module: str
    run_by: str
    environment: str
    base_url: str
    started_at: str
    completed_at: str
    total_duration_ms: float
    summary: dict
    results: list[CaseResult]
    staging_approval: str | None = None
    runner_version: str = ""
    schema_version: int = SCHEMA_VERSION

    def to_dict(self) -> dict:
        data = asdict(self)
        data["results"] = [r.to_dict() for r in self.results]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "RunRecord":
        results = [CaseResult(**r) for r in data.get("results", [])]
        fields = {k: v for k, v in data.items() if k != "results"}
        return cls(results=results, **fields)
