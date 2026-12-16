"""Load and strictly validate JSON test-suite files."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from . import assertions, safety
from .models import (
    DEFAULT_TIMEOUT,
    MAX_TIMEOUT,
    METHODS_WITH_BODY,
    SCHEMA_VERSION,
    SUPPORTED_METHODS,
    CaseDefinition,
    SuiteError,
)

MAX_SUITE_BYTES = 1_000_000

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")
_TAG_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
_SUITE_KEYS = {"schema_version", "module", "description", "tests"}
_REQUIRED_CASE_KEYS = ("id", "module", "owner", "name", "method", "endpoint", "expected_status")
_CASE_KEYS = set(_REQUIRED_CASE_KEYS) | {
    "description",
    "headers",
    "query",
    "body",
    "assertions",
    "timeout",
    "tags",
    "auth_env",
    "requires_env",
    "blocked_reason",
    "role",
    "language",
}


@dataclass(frozen=True)
class ModuleInfo:
    id: str
    label: str
    filename: str


MODULES: dict[str, ModuleInfo] = {
    m.id: m
    for m in (
        ModuleInfo("ai_layer", "AI Layer", "ai_layer.json"),
        ModuleInfo("assistant", "Assistant", "assistant.json"),
        ModuleInfo("operations", "Operations", "operations.json"),
        ModuleInfo("finance_hr", "Finance & HR", "finance_hr.json"),
        ModuleInfo("monitoring", "Monitoring", "monitoring.json"),
    )
}


@dataclass(frozen=True)
class Suite:
    module: str
    description: str
    cases: tuple[CaseDefinition, ...]
    path: Path


def _normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower().replace("&", "and"))


def _alias_table() -> dict[str, str]:
    table: dict[str, str] = {}
    for info in MODULES.values():
        for alias in (info.id, info.label, info.label.replace("&", "")):
            table[_normalise(alias)] = info.id
    table[_normalise("finance_hr")] = "finance_hr"
    table[_normalise("financehr")] = "finance_hr"
    return table


def resolve_module(text: str) -> str:
    """Map 'AI Layer', 'ai-layer', 'Finance & HR', ... to a module id."""
    found = _alias_table().get(_normalise(text or ""))
    if not found:
        raise SuiteError(
            f"Unknown module {text!r}. Choose one of: "
            + ", ".join(f"{m.id} ({m.label})" for m in MODULES.values())
        )
    return found


def suite_path(module: str, suites_dir: Path) -> Path:
    return Path(suites_dir) / MODULES[resolve_module(module)].filename


# ------------------------------------------------------------------ parsing


def _check_secret_free(obj: Any, where: str, errors: list[str]) -> None:
    if isinstance(obj, str):
        if safety.looks_like_secret(obj):
            errors.append(f"{where} looks like a hardcoded credential; use ${{VIDYRO_TEST_...}}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _check_secret_free(v, f"{where}.{k}", errors)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _check_secret_free(v, f"{where}[{i}]", errors)


def _parse_status(value: Any, errors: list[str]) -> tuple[int, ...]:
    items = value if isinstance(value, list) else [value]
    out: list[int] = []
    for item in items:
        if isinstance(item, bool) or not isinstance(item, int) or not 100 <= item <= 599:
            errors.append("expected_status must be an HTTP status (100-599) or a non-empty list of them")
            return ()
        out.append(item)
    if not out:
        errors.append("expected_status must not be empty")
    return tuple(out)


def parse_case(raw: Any, suite_module: str | None) -> tuple[CaseDefinition | None, list[str]]:
    """Validate one test case. Returns (case, errors); case is None when invalid."""
    errors: list[str] = []
    if not isinstance(raw, dict):
        return None, ["test case must be a JSON object"]

    for key in sorted(set(raw) - _CASE_KEYS):
        errors.append(f"unknown field {key!r} (test files are data only; see README for allowed fields)")
    for key in _REQUIRED_CASE_KEYS:
        if key not in raw:
            errors.append(f"missing required field {key!r}")
    if errors:
        return None, errors

    cid = raw["id"]
    if not isinstance(cid, str) or not _ID_RE.match(cid):
        errors.append("id must be 1-64 characters: letters, digits, '.', '_' or '-'")
    for key in ("owner", "name"):
        if not isinstance(raw[key], str) or not raw[key].strip():
            errors.append(f"{key} must be a non-empty string")

    module = None
    try:
        module = resolve_module(raw["module"]) if isinstance(raw["module"], str) else None
    except SuiteError:
        module = None
    if module is None:
        errors.append(f"module {raw['module']!r} is not a known module")
    elif suite_module and module != suite_module:
        errors.append(f"module {module!r} does not match the suite's module {suite_module!r}")

    method = raw["method"].upper() if isinstance(raw["method"], str) else None
    if method not in SUPPORTED_METHODS:
        errors.append(f"method must be one of {', '.join(SUPPORTED_METHODS)}")

    endpoint_problem = safety.validate_endpoint(raw["endpoint"])
    if endpoint_problem:
        errors.append(endpoint_problem)

    expected = _parse_status(raw["expected_status"], errors)

    description = raw.get("description", "")
    if not isinstance(description, str):
        errors.append("description must be a string")
        description = ""

    headers = raw.get("headers", {})
    if not isinstance(headers, dict):
        errors.append("headers must be an object")
        headers = {}
    else:
        errors.extend(safety.header_errors(headers))

    params = raw.get("query", {})
    if not isinstance(params, dict):
        errors.append("query must be an object")
        params = {}
    else:
        for k, v in params.items():
            if isinstance(v, (dict, list)) or v is None:
                errors.append(f"query parameter {k!r} must be a string, number or boolean")

    body = raw.get("body")
    if body is not None and method is not None and method not in METHODS_WITH_BODY:
        errors.append(f"{method} requests cannot have a body")

    asserts = raw.get("assertions", [])
    if not isinstance(asserts, list):
        errors.append("assertions must be a list")
        asserts = []
    for i, a in enumerate(asserts):
        errors.extend(f"assertions[{i}]: {e}" for e in assertions.validate_assertion(a))

    timeout = raw.get("timeout", DEFAULT_TIMEOUT)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= MAX_TIMEOUT:
        errors.append(f"timeout must be a number of seconds greater than 0 and at most {MAX_TIMEOUT:g}")
        timeout = DEFAULT_TIMEOUT

    tags = raw.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) and _TAG_RE.match(t) for t in tags):
        errors.append("tags must be a list of short strings (letters, digits, '.', '_', '-')")
        tags = []

    auth_env = raw.get("auth_env")
    if auth_env is not None:
        problem = safety.env_name_error(auth_env)
        if problem:
            errors.append(f"auth_env: {problem}")

    requires = raw.get("requires_env", [])
    if not isinstance(requires, list):
        errors.append("requires_env must be a list of variable names")
        requires = []
    for name in requires:
        problem = safety.env_name_error(name)
        if problem:
            errors.append(f"requires_env: {problem}")

    blocked = raw.get("blocked_reason")
    if blocked is not None and (not isinstance(blocked, str) or not blocked.strip()):
        errors.append("blocked_reason must be a non-empty string when present")

    for key in ("role", "language"):
        if key in raw and raw[key] is not None and not isinstance(raw[key], str):
            errors.append(f"{key} must be a string")

    for name in safety.collect_placeholders([headers, params, body]):
        problem = safety.env_name_error(name)
        if problem:
            errors.append(f"placeholder ${{{name}}}: {problem}")
    for section, content in (("headers", headers), ("query", params), ("body", body)):
        _check_secret_free(content, section, errors)

    if errors:
        return None, errors

    return (
        CaseDefinition(
            id=cid,
            module=module,  # type: ignore[arg-type]
            owner=raw["owner"].strip(),
            name=raw["name"].strip(),
            description=description,
            method=method,  # type: ignore[arg-type]
            endpoint=raw["endpoint"],
            headers=dict(headers),
            params=dict(params),
            body=body,
            expected_status=expected,
            assertions=tuple(asserts),
            timeout=float(timeout),
            tags=tuple(tags),
            auth_env=auth_env,
            requires_env=tuple(requires),
            blocked_reason=blocked.strip() if isinstance(blocked, str) else None,
            role=raw.get("role"),
            language=raw.get("language"),
        ),
        [],
    )


def load_suite_file(path: Path | str, expected_module: str | None = None) -> Suite:
    """Read, parse and validate a suite file. Raises SuiteError listing every problem."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError:
        raise SuiteError(f"Suite file not found: {path}") from None
    if size > MAX_SUITE_BYTES:
        raise SuiteError(f"Suite file {path.name} is larger than {MAX_SUITE_BYTES} bytes")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SuiteError(
            f"{path.name} is not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})"
        ) from None
    except (OSError, UnicodeDecodeError) as exc:
        raise SuiteError(f"Cannot read {path.name}: {exc}") from None

    if not isinstance(data, dict):
        raise SuiteError(f"{path.name}: top level must be a JSON object with a 'tests' list")
    problems: list[str] = []
    for key in sorted(set(data) - _SUITE_KEYS):
        problems.append(f"unknown top-level field {key!r}")
    if "schema_version" in data and data["schema_version"] != SCHEMA_VERSION:
        problems.append(f"schema_version must be {SCHEMA_VERSION}")
    if not isinstance(data.get("tests"), list):
        problems.append("'tests' must be a list")
    module = None
    try:
        module = resolve_module(data["module"]) if isinstance(data.get("module"), str) else None
    except SuiteError:
        module = None
    if module is None:
        problems.append("'module' is missing or not a known module")
    elif expected_module and module != resolve_module(expected_module):
        problems.append(f"suite is for module {module!r}, expected {expected_module!r}")
    if problems:
        raise SuiteError(f"{path.name} is invalid:", problems)

    cases: list[CaseDefinition] = []
    seen: dict[str, int] = {}
    for index, raw in enumerate(data["tests"], start=1):
        label = raw.get("id") if isinstance(raw, dict) and isinstance(raw.get("id"), str) else f"#{index}"
        case, errs = parse_case(raw, module)
        problems.extend(f"test {label}: {e}" for e in errs)
        if case:
            if case.id in seen:
                problems.append(f"test {label}: duplicate id (also test #{seen[case.id]})")
            seen[case.id] = index
            cases.append(case)
    if problems:
        raise SuiteError(f"{path.name} is invalid:", problems)

    description = data.get("description", "")
    return Suite(module, description if isinstance(description, str) else "", tuple(cases), path)


def load_module_suite(module: str, suites_dir: Path) -> Suite:
    module_id = resolve_module(module)
    return load_suite_file(suite_path(module_id, suites_dir), expected_module=module_id)


def select_cases(
    cases: Iterable[CaseDefinition],
    ids: Iterable[str] = (),
    tags: Iterable[str] = (),
    owner: str | None = None,
) -> list[CaseDefinition]:
    """Filter cases. Unknown ids are an error rather than being silently ignored."""
    cases = list(cases)
    ids, tags = list(ids), set(tags)
    if ids:
        known = {c.id for c in cases}
        missing = [i for i in ids if i not in known]
        if missing:
            raise SuiteError(f"Unknown test id(s): {', '.join(missing)}")
        cases = [c for c in cases if c.id in set(ids)]
    if tags:
        cases = [c for c in cases if tags & set(c.tags)]
    if owner:
        cases = [c for c in cases if c.owner.lower() == owner.strip().lower()]
    return cases
