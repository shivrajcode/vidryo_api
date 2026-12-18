"""Mask student names, student IDs and contact details before any AI call.

    masker = PiiMasker(terms)
    masked = masker.mask("Ram Sharma (STU-001) scored 85")
    # -> "[STUDENT_1] ([ID_1]) scored 85"
    masker.unmask(ai_output)   # puts the real values back

* The token <-> value mapping lives only in this object (memory); it is
  never logged or stored.
* The same value always gets the same token within one request, so the
  AI can refer to a student consistently.
* Matching is case-insensitive, whole-word, longest term first (so
  "Ram Sharma" wins over "Ram", and "Ram" never matches inside "Ramesh").
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.modules.ai_layer.schemas import PiiKind, PiiTerm

# Patterns masked even when not in the known-term list.
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Nepal mobiles (97x/98x/96x, 10 digits) with optional +977 / 977 prefix.
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?977[-\s]?)?9[678]\d{8}(?!\d)")

_MIN_TERM_LEN = 2


class PiiMasker:
    def __init__(self, terms: Iterable[PiiTerm] = ()) -> None:
        # value (casefolded) -> kind; first kind wins
        self._kinds: dict[str, PiiKind] = {}
        for t in terms:
            value = " ".join(t.value.split())  # normalise whitespace
            if len(value) >= _MIN_TERM_LEN:
                self._kinds.setdefault(value.casefold(), t.kind)

        self._term_re: re.Pattern[str] | None = None
        if self._kinds:
            alternation = "|".join(
                _term_pattern(v) for v in sorted(self._kinds, key=len, reverse=True)
            )
            self._term_re = re.compile(rf"(?<!\w)(?:{alternation})(?!\w)", re.IGNORECASE)

        self._token_for: dict[str, str] = {}   # casefolded value -> token
        self._value_for: dict[str, str] = {}   # token -> original value (first seen spelling)
        self._counters: dict[str, int] = {}

    @property
    def mapping_size(self) -> int:
        return len(self._value_for)

    def mask(self, text: str) -> str:
        if not text:
            return text
        if self._term_re is not None:
            text = self._term_re.sub(
                lambda m: self._token(m.group(0), self._kinds[" ".join(m.group(0).split()).casefold()].name),
                text,
            )
        text = _EMAIL_RE.sub(lambda m: self._token(m.group(0), "EMAIL"), text)
        text = _PHONE_RE.sub(lambda m: self._token(m.group(0), "PHONE"), text)
        return text

    def unmask(self, text: str) -> str:
        if not text or not self._value_for:
            return text
        # Accept "[STUDENT_1]" and also "STUDENT_1" if the model dropped the brackets.
        pattern = re.compile(
            r"\[?\b(" + "|".join(re.escape(t.strip("[]")) for t in self._value_for) + r")\b\]?"
        )
        return pattern.sub(lambda m: self._value_for.get(f"[{m.group(1)}]", m.group(0)), text)

    def _token(self, original: str, label: str) -> str:
        key = f"{label}:{' '.join(original.split()).casefold()}"
        token = self._token_for.get(key)
        if token is None:
            self._counters[label] = self._counters.get(label, 0) + 1
            token = f"[{label}_{self._counters[label]}]"
            self._token_for[key] = token
            self._value_for[token] = original
        return token


def _term_pattern(value: str) -> str:
    # allow any run of whitespace between words of a name
    return r"\s+".join(re.escape(part) for part in value.split(" "))
