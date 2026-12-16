"""Runner configuration, read only from environment variables."""

from __future__ import annotations

import getpass
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from . import safety
from .models import ConfigError

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_SUITES_DIR = PACKAGE_DIR / "test_suites"
DEFAULT_RESULTS_DIR = PACKAGE_DIR / "results"
DEFAULT_BODY_CHARS = 300
MAX_BODY_CHARS = 2000


@dataclass(frozen=True)
class RunnerConfig:
    environment: str
    base_url: str
    suites_dir: Path
    results_dir: Path
    run_by: str
    staging_approval: str | None
    body_snippet_chars: int


def _default_user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # pragma: no cover - depends on the OS account
        return "unknown"


def load_config(
    env: Mapping[str, str] | None = None,
    *,
    suites_dir: Path | None = None,
    results_dir: Path | None = None,
    run_by: str | None = None,
) -> RunnerConfig:
    """Build a validated config. Raises SafetyError / ConfigError."""
    env = os.environ if env is None else env

    environment = env.get(safety.ENV_ENVIRONMENT, safety.LOCAL).strip().lower() or safety.LOCAL
    raw_url = env.get(safety.ENV_BASE_URL, "").strip() or safety.DEFAULT_BASE_URL
    base_url, approval = safety.validate_base_url(raw_url, environment, env)

    raw_chars = env.get(safety.ENV_BODY_CHARS, "").strip()
    try:
        chars = int(raw_chars) if raw_chars else DEFAULT_BODY_CHARS
    except ValueError:
        raise ConfigError(f"{safety.ENV_BODY_CHARS} must be a whole number") from None
    if not 0 <= chars <= MAX_BODY_CHARS:
        raise ConfigError(f"{safety.ENV_BODY_CHARS} must be between 0 and {MAX_BODY_CHARS}")

    if results_dir is None:
        configured = env.get(safety.ENV_RESULTS_DIR, "").strip()
        results_dir = Path(configured) if configured else DEFAULT_RESULTS_DIR

    return RunnerConfig(
        environment=environment,
        base_url=base_url,
        suites_dir=suites_dir or DEFAULT_SUITES_DIR,
        results_dir=Path(results_dir),
        run_by=(run_by or env.get(safety.ENV_RUN_BY, "").strip() or _default_user()),
        staging_approval=approval,
        body_snippet_chars=chars,
    )
