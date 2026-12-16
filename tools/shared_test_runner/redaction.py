"""Remove secrets from any text before it is displayed or stored."""

from __future__ import annotations

from typing import Iterable, Mapping

from .safety import ENV_PREFIX, SECRET_PATTERNS

MASK = "***REDACTED***"
_SECRET_NAME_HINTS = ("TOKEN", "SECRET", "KEY", "PASSWORD", "PASS", "JWT")
_MIN_SECRET_LENGTH = 6


class Redactor:
    def __init__(self, secrets: Iterable[str] = ()):
        # Longest first so a secret that contains another is masked whole.
        self._secrets = sorted(
            {s for s in secrets if isinstance(s, str) and len(s) >= _MIN_SECRET_LENGTH},
            key=len,
            reverse=True,
        )

    def add(self, *values: str) -> None:
        self.__init__([*self._secrets, *values])  # type: ignore[misc]

    def redact(self, text: str) -> str:
        if not text:
            return text
        for secret in self._secrets:
            text = text.replace(secret, MASK)
        return scrub_patterns(text)


def scrub_patterns(text: str) -> str:
    """Mask anything shaped like a JWT, bearer token or Supabase key."""
    for pattern in SECRET_PATTERNS:
        text = pattern.sub(MASK, text)
    return text


def secrets_from_env(env: Mapping[str, str]) -> list[str]:
    """Values of every VIDYRO_TEST_* variable whose name suggests a credential."""
    return [
        value
        for name, value in env.items()
        if name.startswith(ENV_PREFIX) and any(h in name for h in _SECRET_NAME_HINTS) and value
    ]
