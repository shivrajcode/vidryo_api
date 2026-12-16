"""Local run history: one JSON file per run under <results_dir>/runs/."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from .models import RunRecord, StorageError

_RUN_ID_RE = re.compile(r"^RUN-\d{8}-\d{6}-[0-9a-f]{8}$")
_PREFIX_RE = re.compile(r"^RUN-[0-9a-f-]{0,24}$")


class RunStore:
    def __init__(self, results_dir: Path):
        self.runs_dir = Path(results_dir) / "runs"
        self.skipped: list[str] = []  # unreadable files found by the last listing

    def save(self, record: RunRecord) -> Path:
        if not _RUN_ID_RE.match(record.run_id):
            raise StorageError(f"Refusing to save malformed run id {record.run_id!r}")
        try:
            self.runs_dir.mkdir(parents=True, exist_ok=True)
            target = self.runs_dir / f"{record.run_id}.json"
            if target.exists():
                raise StorageError(f"Run {record.run_id} already exists; not overwriting")
            fd, tmp = tempfile.mkstemp(dir=self.runs_dir, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(record.to_dict(), fh, indent=2, ensure_ascii=False)
                os.replace(tmp, target)  # atomic: no half-written run files
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
        except OSError as exc:
            raise StorageError(f"Could not save run {record.run_id}: {exc}") from None
        return target

    def _read(self, path: Path) -> RunRecord:
        try:
            return RunRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise StorageError(f"Run file {path.name} is unreadable: {exc}") from None

    def resolve_id(self, run_id: str) -> str:
        """Accept a full run id or a unique prefix such as 'RUN-20261215-1030'."""
        run_id = (run_id or "").strip()
        if _RUN_ID_RE.match(run_id):
            return run_id
        if not _PREFIX_RE.match(run_id) or len(run_id) < 8:
            raise StorageError(f"{run_id!r} is not a valid run id")
        matches = sorted(p.stem for p in self.runs_dir.glob(run_id + "*.json")) if self.runs_dir.is_dir() else []
        if not matches:
            raise StorageError(f"No run matches {run_id!r}")
        if len(matches) > 1:
            raise StorageError(f"{run_id!r} is ambiguous ({len(matches)} runs match); give more characters")
        return matches[0]

    def get(self, run_id: str) -> RunRecord:
        full = self.resolve_id(run_id)
        path = self.runs_dir / f"{full}.json"
        if not path.is_file():
            raise StorageError(f"Run {full} not found")
        return self._read(path)

    def list_runs(self, module: str | None = None, limit: int | None = None) -> list[RunRecord]:
        """Newest first. Corrupt files are skipped and reported in ``self.skipped``."""
        self.skipped = []
        if not self.runs_dir.is_dir():
            return []
        records: list[RunRecord] = []
        for path in self.runs_dir.glob("RUN-*.json"):
            try:
                records.append(self._read(path))
            except StorageError:
                self.skipped.append(path.name)
        if module:
            records = [r for r in records if r.module == module]
        records.sort(key=lambda r: (r.started_at, r.run_id), reverse=True)
        return records[:limit] if limit else records
