"""Declarative response assertions. No code is ever evaluated from a suite file."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

_MISSING = object()
MAX_PATTERN_LENGTH = 200
_TOKEN_RE = re.compile(r"(?:\.?([A-Za-z0-9_\-]+))|(?:\[(\d+)\])")
_JSON_TYPES = ("string", "number", "integer", "boolean", "array", "object", "null")


@dataclass
class ResponseView:
    status: int
    headers: dict[str, str]
    text: str
    elapsed_ms: float
    _json: Any = field(default=_MISSING, repr=False)

    def json(self) -> Any:
        if self._json is _MISSING:
            try:
                self._json = json.loads(self.text)
            except ValueError:
                self._json = _MISSING
                raise
        return self._json


# ------------------------------------------------------------------ helpers


def parse_path(path: str) -> list[str | int]:
    s = path.strip()
    if s.startswith("$"):
        s = s[1:]
    tokens: list[str | int] = []
    pos = 0
    while pos < len(s):
        m = _TOKEN_RE.match(s, pos)
        if not m or m.end() == pos:
            raise ValueError(f"invalid path {path!r}")
        tokens.append(m.group(1) if m.group(1) is not None else int(m.group(2)))
        pos = m.end()
    return tokens


def _resolve(data: Any, tokens: list[str | int]) -> Any:
    cur = data
    for t in tokens:
        if isinstance(t, int):
            if not isinstance(cur, list) or t >= len(cur):
                return _MISSING
            cur = cur[t]
        else:
            if not isinstance(cur, dict) or t not in cur:
                return _MISSING
            cur = cur[t]
    return cur


def _strict_eq(a: Any, b: Any) -> bool:
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    return a == b


def _short(value: Any, limit: int = 80) -> str:
    text = repr(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _type_matches(value: Any, expected: str) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return value is None


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ---------------------------------------------------------------- evaluators
# Each returns (ok, message). ``message`` explains a failure.


def _json_value(view: ResponseView, path: str):
    try:
        data = view.json()
    except ValueError:
        return _MISSING, "response body is not valid JSON"
    return _resolve(data, parse_path(path)), None


def _ev_body_contains(a, v):
    ok = a["value"] in v.text
    return ok, f"body does not contain {_short(a['value'])}"


def _ev_body_not_contains(a, v):
    ok = a["value"] not in v.text
    return ok, f"body unexpectedly contains {_short(a['value'])}"


def _ev_body_regex(a, v):
    ok = re.search(a["pattern"], v.text) is not None
    return ok, f"body does not match pattern {_short(a['pattern'])}"


def _ev_json_equals(a, v):
    val, err = _json_value(v, a["path"])
    if err:
        return False, err
    if val is _MISSING:
        return False, f"{a['path']} not found in response"
    return _strict_eq(val, a["value"]), f"{a['path']} is {_short(val)}, expected {_short(a['value'])}"


def _ev_json_not_equals(a, v):
    val, err = _json_value(v, a["path"])
    if err:
        return False, err
    if val is _MISSING:
        return True, ""
    return (not _strict_eq(val, a["value"])), f"{a['path']} is unexpectedly {_short(val)}"


def _ev_json_exists(a, v):
    val, err = _json_value(v, a["path"])
    if err:
        return False, err
    return val is not _MISSING, f"{a['path']} not found in response"


def _ev_json_absent(a, v):
    val, err = _json_value(v, a["path"])
    if err:
        return False, err
    return val is _MISSING, f"{a['path']} is present but should be absent"


def _ev_json_type(a, v):
    val, err = _json_value(v, a["path"])
    if err:
        return False, err
    if val is _MISSING:
        return False, f"{a['path']} not found in response"
    return _type_matches(val, a["value"]), f"{a['path']} is {type(val).__name__}, expected {a['value']}"


def _ev_json_contains(a, v):
    val, err = _json_value(v, a["path"])
    if err:
        return False, err
    if val is _MISSING:
        return False, f"{a['path']} not found in response"
    needle = a["value"]
    if isinstance(val, str):
        ok = isinstance(needle, str) and needle in val
    elif isinstance(val, list):
        ok = any(_strict_eq(item, needle) for item in val)
    elif isinstance(val, dict):
        ok = isinstance(needle, str) and needle in val
    else:
        ok = False
    return ok, f"{a['path']} ({_short(val)}) does not contain {_short(needle)}"


def _ev_json_regex(a, v):
    val, err = _json_value(v, a["path"])
    if err:
        return False, err
    if val is _MISSING:
        return False, f"{a['path']} not found in response"
    ok = isinstance(val, str) and re.search(a["pattern"], val) is not None
    return ok, f"{a['path']} ({_short(val)}) does not match {_short(a['pattern'])}"


def _ev_json_gt(a, v):
    val, err = _json_value(v, a["path"])
    if err:
        return False, err
    ok = _is_number(val) and val > a["value"]
    return ok, f"{a['path']} is {_short(val) if val is not _MISSING else 'missing'}, expected > {a['value']}"


def _ev_json_lt(a, v):
    val, err = _json_value(v, a["path"])
    if err:
        return False, err
    ok = _is_number(val) and val < a["value"]
    return ok, f"{a['path']} is {_short(val) if val is not _MISSING else 'missing'}, expected < {a['value']}"


def _ev_json_length(a, v):
    val, err = _json_value(v, a["path"])
    if err:
        return False, err
    if not isinstance(val, (list, dict, str)):
        return False, f"{a['path']} has no length"
    return len(val) == a["value"], f"{a['path']} has length {len(val)}, expected {a['value']}"


def _ev_header_equals(a, v):
    actual = v.headers.get(a["name"].lower())
    return actual == a["value"], f"header {a['name']} is {_short(actual)}, expected {_short(a['value'])}"


def _ev_header_exists(a, v):
    return a["name"].lower() in v.headers, f"header {a['name']} is missing"


def _ev_response_time_lt(a, v):
    return v.elapsed_ms < a["value"], f"response took {v.elapsed_ms:.1f} ms, limit {a['value']} ms"


# type name -> (required keys, optional keys, evaluator)
_SPECS: dict[str, tuple[set[str], set[str], Callable]] = {
    "body_contains": ({"value"}, set(), _ev_body_contains),
    "body_not_contains": ({"value"}, set(), _ev_body_not_contains),
    "body_regex": ({"pattern"}, set(), _ev_body_regex),
    "json_equals": ({"path", "value"}, set(), _ev_json_equals),
    "json_not_equals": ({"path", "value"}, set(), _ev_json_not_equals),
    "json_exists": ({"path"}, set(), _ev_json_exists),
    "json_absent": ({"path"}, set(), _ev_json_absent),
    "json_type": ({"path", "value"}, set(), _ev_json_type),
    "json_contains": ({"path", "value"}, set(), _ev_json_contains),
    "json_regex": ({"path", "pattern"}, set(), _ev_json_regex),
    "json_gt": ({"path", "value"}, set(), _ev_json_gt),
    "json_lt": ({"path", "value"}, set(), _ev_json_lt),
    "json_length": ({"path", "value"}, set(), _ev_json_length),
    "header_equals": ({"name", "value"}, set(), _ev_header_equals),
    "header_exists": ({"name"}, set(), _ev_header_exists),
    "response_time_lt": ({"value"}, set(), _ev_response_time_lt),
}

ASSERTION_TYPES = tuple(_SPECS)


def validate_assertion(a: Any) -> list[str]:
    if not isinstance(a, dict):
        return ["assertion must be an object"]
    kind = a.get("type")
    if kind not in _SPECS:
        return [f"unknown assertion type {kind!r} (allowed: {', '.join(ASSERTION_TYPES)})"]
    required, optional, _ = _SPECS[kind]
    errors: list[str] = []
    allowed = required | optional | {"type"}
    for key in sorted(set(a) - allowed):
        errors.append(f"{kind}: unknown key {key!r}")
    for key in sorted(required - set(a)):
        errors.append(f"{kind}: missing key {key!r}")
    if errors:
        return errors

    if "path" in required:
        if not isinstance(a["path"], str):
            errors.append(f"{kind}: path must be a string")
        else:
            try:
                parse_path(a["path"])
            except ValueError as exc:
                errors.append(f"{kind}: {exc}")
    if "pattern" in required:
        p = a["pattern"]
        if not isinstance(p, str) or not p or len(p) > MAX_PATTERN_LENGTH:
            errors.append(f"{kind}: pattern must be a string of 1-{MAX_PATTERN_LENGTH} characters")
        else:
            try:
                re.compile(p)
            except re.error as exc:
                errors.append(f"{kind}: invalid regular expression ({exc})")
    if "name" in required and (not isinstance(a["name"], str) or not a["name"]):
        errors.append(f"{kind}: name must be a non-empty string")
    if kind in ("body_contains", "body_not_contains") and not isinstance(a["value"], str):
        errors.append(f"{kind}: value must be a string")
    if kind == "header_equals" and not isinstance(a["value"], str):
        errors.append(f"{kind}: value must be a string")
    if kind == "json_type" and a["value"] not in _JSON_TYPES:
        errors.append(f"{kind}: value must be one of {', '.join(_JSON_TYPES)}")
    if kind in ("json_gt", "json_lt", "response_time_lt") and not _is_number(a["value"]):
        errors.append(f"{kind}: value must be a number")
    if kind == "json_length" and not (isinstance(a["value"], int) and not isinstance(a["value"], bool)):
        errors.append(f"{kind}: value must be an integer")
    return errors


def evaluate(a: dict, view: ResponseView) -> tuple[bool, str]:
    """Run one validated assertion. Returns (passed, failure message)."""
    ok, message = _SPECS[a["type"]][2](a, view)
    return bool(ok), ("" if ok else message)


def describe(a: dict) -> str:
    """Short human-readable form used for the 'expected result' column."""
    kind = a["type"]
    if kind in ("body_contains", "body_not_contains"):
        return f"{kind.replace('_', ' ')} {_short(a['value'], 40)}"
    if kind == "body_regex":
        return f"body matches {_short(a['pattern'], 40)}"
    if kind in ("json_exists", "json_absent"):
        return f"{a['path']} {'exists' if kind == 'json_exists' else 'absent'}"
    if kind == "json_type":
        return f"{a['path']} is {a['value']}"
    if kind in ("header_equals",):
        return f"header {a['name']} = {_short(a['value'], 30)}"
    if kind == "header_exists":
        return f"header {a['name']} exists"
    if kind == "response_time_lt":
        return f"response time < {a['value']} ms"
    op = {
        "json_equals": "==",
        "json_not_equals": "!=",
        "json_contains": "contains",
        "json_regex": "matches",
        "json_gt": ">",
        "json_lt": "<",
        "json_length": "length ==",
    }[kind]
    rhs = a.get("pattern", a.get("value"))
    return f"{a['path']} {op} {_short(rhs, 40)}"
