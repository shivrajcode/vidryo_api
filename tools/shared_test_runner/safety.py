"""Every safety rule in one place.

Rules enforced here:
* Base URL must be loopback (default) or an explicitly approved staging host.
  Production is never allowed.
* Endpoints are relative paths only, so a test file can never point a request
  at another host.
* Test files may only read environment variables named ``VIDYRO_TEST_*``, so a
  suite can never exfiltrate ``SUPABASE_SECRET_KEY`` or any other secret.
* Credentials may not be hardcoded in a suite file.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any, Mapping
from urllib.parse import quote, unquote, urlencode, urlsplit

from .models import SafetyError

ENV_PREFIX = "VIDYRO_TEST_"
ENV_ENVIRONMENT = "VIDYRO_TEST_ENV"
ENV_BASE_URL = "VIDYRO_TEST_BASE_URL"
ENV_STAGING_APPROVAL = "VIDYRO_TEST_STAGING_APPROVAL"
ENV_STAGING_HOST = "VIDYRO_TEST_STAGING_HOST"
ENV_PRODUCTION_HOSTS = "VIDYRO_TEST_PRODUCTION_HOSTS"
ENV_RESULTS_DIR = "VIDYRO_TEST_RESULTS_DIR"
ENV_RUN_BY = "VIDYRO_TEST_RUN_BY"
ENV_BODY_CHARS = "VIDYRO_TEST_BODY_SNIPPET_CHARS"

# Configuration variables: test files may not read these via ${...}.
RESERVED_ENV_NAMES = frozenset(
    {
        ENV_ENVIRONMENT,
        ENV_BASE_URL,
        ENV_STAGING_APPROVAL,
        ENV_STAGING_HOST,
        ENV_PRODUCTION_HOSTS,
        ENV_RESULTS_DIR,
        ENV_RUN_BY,
        ENV_BODY_CHARS,
    }
)

DEFAULT_BASE_URL = "http://localhost:8000"
LOCAL = "local"
STAGING = "staging"

# A staging host name must contain at least one of these labels.
NON_PRODUCTION_LABELS = frozenset(
    {"staging", "stage", "test", "testing", "qa", "uat", "dev", "sandbox", "preview"}
)

_ENV_NAME_RE = re.compile(r"^VIDYRO_TEST_[A-Z0-9_]{1,60}$")
PLACEHOLDER_RE = re.compile(r"\$\{([^}]*)\}")
_HEADER_NAME_RE = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]{1,64}$")
_BAD_ENDPOINT_CHARS_RE = re.compile(r"[\x00-\x20\x7f\\?#]")

FORBIDDEN_HEADERS = frozenset({"host", "content-length", "transfer-encoding", "connection"})
CREDENTIAL_HEADERS = frozenset(
    {"authorization", "proxy-authorization", "cookie", "x-api-key", "apikey", "x-auth-token"}
)

# Patterns that look like real credentials. Used to reject hardcoded secrets in
# suites and to scrub anything that slipped into a report.
SECRET_PATTERNS = (
    re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"),  # JWT
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"\bsb_(?:secret|publishable)_[A-Za-z0-9_-]{6,}"),
)


def looks_like_secret(text: str) -> bool:
    return any(p.search(text) for p in SECRET_PATTERNS)


# ---------------------------------------------------------------- env names


def env_name_error(name: str) -> str | None:
    """Return why ``name`` may not be read by a test file, or None if fine."""
    if not isinstance(name, str) or not _ENV_NAME_RE.match(name):
        return (
            f"environment variable {name!r} is not allowed: test files may only use "
            f"names that start with {ENV_PREFIX} (upper-case letters, digits, _)"
        )
    if name in RESERVED_ENV_NAMES:
        return f"environment variable {name} is runner configuration and cannot be used in a test"
    return None


def collect_placeholders(obj: Any) -> list[str]:
    """All ``${NAME}`` names found in the string values of ``obj`` (in order)."""
    found: list[str] = []

    def walk(o: Any) -> None:
        if isinstance(o, str):
            found.extend(m.group(1) for m in PLACEHOLDER_RE.finditer(o))
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v)

    walk(obj)
    return found


def substitute(obj: Any, values: Mapping[str, str]) -> Any:
    """Replace ``${NAME}`` in every string value using ``values``."""
    if isinstance(obj, str):
        return PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], obj)
    if isinstance(obj, dict):
        return {k: substitute(v, values) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [substitute(v, values) for v in obj]
    return obj


# ------------------------------------------------------------ test content


def header_errors(headers: Mapping[str, Any]) -> list[str]:
    errors = []
    for name, value in headers.items():
        if not isinstance(name, str) or not _HEADER_NAME_RE.match(name):
            errors.append(f"invalid header name {name!r}")
            continue
        low = name.lower()
        if low in FORBIDDEN_HEADERS:
            errors.append(f"header {name!r} may not be set by a test")
        if not isinstance(value, str):
            errors.append(f"header {name!r} must have a string value")
            continue
        if "\r" in value or "\n" in value:
            errors.append(f"header {name!r} contains a line break")
        if low in CREDENTIAL_HEADERS and not PLACEHOLDER_RE.search(value):
            errors.append(
                f"header {name!r} must take its value from an environment variable, "
                f"e.g. \"${{{ENV_PREFIX}TOKEN}}\" (never hardcode credentials)"
            )
    return errors


def validate_endpoint(endpoint: Any) -> str | None:
    """Return an error message if ``endpoint`` is not a safe relative path."""
    if not isinstance(endpoint, str) or not endpoint:
        return "endpoint must be a non-empty string"
    if len(endpoint) > 2000:
        return "endpoint is too long"
    if not endpoint.startswith("/"):
        return "endpoint must be a path starting with '/', not a full URL"
    if endpoint.startswith("//"):
        return "endpoint must not start with '//'"
    if "://" in endpoint:
        return "endpoint must not contain a URL scheme"
    if _BAD_ENDPOINT_CHARS_RE.search(endpoint):
        return "endpoint must not contain spaces, control characters, backslashes, '?' or '#' (use 'query' for parameters)"
    for segment in endpoint.split("/"):
        if unquote(segment) in ("..", "."):
            return "endpoint must not contain '.' or '..' path segments"
    if PLACEHOLDER_RE.search(endpoint):
        return "endpoint must not contain ${...} placeholders"
    return None


def _param_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def build_url(base_url: str, endpoint: str, params: Mapping[str, Any] | None = None) -> str:
    """Join ``base_url`` + ``endpoint`` + query and prove it stays on the base host."""
    problem = validate_endpoint(endpoint)
    if problem:
        raise SafetyError(problem)
    # Percent-encode anything unusual but keep path structure and existing %xx.
    path = quote(endpoint, safe="/%:@!$&'()*+,;=-._~")
    url = base_url.rstrip("/") + path
    if params:
        url += "?" + urlencode({k: _param_value(v) for k, v in params.items()})
    base, target = urlsplit(base_url), urlsplit(url)
    if (target.scheme, target.netloc.lower()) != (base.scheme, base.netloc.lower()):
        raise SafetyError("request URL would leave the configured base URL")
    return url


# ------------------------------------------------------------- base URL


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    host = host.strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


def validate_base_url(raw: str, environment: str, env: Mapping[str, str]) -> tuple[str, str | None]:
    """Validate the target and return ``(normalised_base_url, staging_approval)``.

    Raises SafetyError with an actionable message on any violation.
    """
    if environment not in (LOCAL, STAGING):
        raise SafetyError(
            f"{ENV_ENVIRONMENT} must be 'local' or 'staging', got {environment!r}. "
            "Running against production is never allowed."
        )
    if env.get("APP_ENV", "").strip().lower() in ("prod", "production"):
        raise SafetyError("APP_ENV is set to production in this shell; refusing to run any tests.")

    parts = urlsplit((raw or "").strip())
    try:
        parts.port  # noqa: B018 - raises ValueError for a bad port
    except ValueError:
        raise SafetyError("base URL has an invalid port") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SafetyError("base URL must look like http://localhost:8000")
    if "@" in parts.netloc:
        raise SafetyError("base URL must not contain credentials")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise SafetyError("base URL must be only scheme://host[:port] (no path, query or fragment)")

    host = parts.hostname.lower()
    base = f"{parts.scheme}://{parts.netloc.lower()}"

    if environment == LOCAL:
        if not is_loopback_host(host):
            raise SafetyError(
                f"{host!r} is not localhost. The default 'local' environment only allows "
                "localhost, 127.0.0.1 or ::1. To use a staging server see 'How to configure "
                "staging safely' in the README (needs explicit configuration and written approval)."
            )
        return base, None

    # ---- staging: every condition is required
    approval = env.get(ENV_STAGING_APPROVAL, "").strip()
    if len(approval) < 5:
        raise SafetyError(
            f"Staging needs written approval: set {ENV_STAGING_APPROVAL} to the approval "
            "reference (e.g. the team lead's message/ticket id)."
        )
    allowed_host = env.get(ENV_STAGING_HOST, "").strip().lower()
    if not allowed_host or allowed_host != host:
        raise SafetyError(
            f"Staging needs {ENV_STAGING_HOST} set to exactly the host being tested ({host!r})."
        )
    if parts.scheme != "https":
        raise SafetyError("Staging must use https://")
    if _is_ip_literal(host) or is_loopback_host(host):
        raise SafetyError("Staging must use a host name, not an IP address or localhost")
    if host.endswith((".supabase.co", ".supabase.in")):
        raise SafetyError("The database host is not a test target")
    for entry in env.get(ENV_PRODUCTION_HOSTS, "").split(","):
        entry = entry.strip().lower()
        if entry and (host == entry or host.endswith("." + entry)):
            raise SafetyError(f"{host!r} is listed in {ENV_PRODUCTION_HOSTS}: refusing to run")
    if not (set(re.split(r"[.\-]", host)) & NON_PRODUCTION_LABELS):
        raise SafetyError(
            f"{host!r} does not look like a non-production host (expected a label such as "
            f"{', '.join(sorted(NON_PRODUCTION_LABELS))}). Refusing to run."
        )
    return base, approval
