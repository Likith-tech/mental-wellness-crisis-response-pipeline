"""Checkpoint / resume: a per-chapter state machine with hashed checkpoints.

States: NOT_STARTED -> EXTRACTED -> GENERATED -> AUDITED -> PASSED | FAILED
(plus SKIPPED for a chapter that could not be generated, e.g. provider
timeout, and STALE when the source PDF changed since the checkpoint).

Each checkpoint is a JSON file checkpoints/<chapter_id>.json:
  {chapter_id, state, input_sha256, output_sha256, run_id, stage,
   score, audit_errors, updated_at}

Rules:
- Idempotent re-runs: a chapter whose checkpoint is PASSED/FAILED with a
  matching input hash is skipped unless --force or --chapter targets it.
- Stale detection: input_sha256 differs from the checkpoint -> the
  checkpoint is stale; the chapter is regenerated from scratch.
- Resume: --resume continues from the last checkpoint, processing only
  chapters that are not in a terminal state (or are stale).
- Targeted repair: --chapter CH-03 regenerates and re-audits only that
  chapter, leaving the others untouched.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

STATES = ["NOT_STARTED", "EXTRACTED", "GENERATED", "AUDITED",
          "PASSED", "FAILED", "SKIPPED", "STALE"]
TERMINAL_STATES = {"PASSED", "FAILED"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_json(obj) -> str:
    return _hash_bytes(json.dumps(obj, sort_keys=True).encode("utf-8"))


class CheckpointStore:
    def __init__(self, checkpoint_dir: str | Path):
        self.dir = Path(checkpoint_dir)
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, chapter_id: str) -> Path:
        return self.dir / f"{chapter_id}.json"

    def load(self, chapter_id: str) -> dict | None:
        path = self._path(chapter_id)
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None  # corrupt checkpoint: treat as absent, regenerate

    def save(self, chapter_id: str, state: str, input_sha256: str,
             output_sha256: str | None = None, run_id: str = "",
             score: float | None = None, audit_errors: list | None = None) -> dict:
        record = {
            "chapter_id": chapter_id,
            "state": state,
            "input_sha256": input_sha256,
            "output_sha256": output_sha256,
            "run_id": run_id,
            "score": score,
            "audit_errors": audit_errors or [],
            "updated_at": _now(),
        }
        self._path(chapter_id).write_text(json.dumps(record, indent=2),
                                          encoding="utf-8")
        return record

    def is_stale(self, chapter_id: str, current_input_sha256: str) -> bool:
        record = self.load(chapter_id)
        if record is None:
            return False
        return record.get("input_sha256") != current_input_sha256

    def should_skip(self, chapter_id: str, current_input_sha256: str,
                    force: bool = False) -> tuple[bool, str]:
        """Idempotency: skip only a terminal checkpoint with a matching hash."""
        if force:
            return False, "forced"
        record = self.load(chapter_id)
        if record is None:
            return False, "no checkpoint"
        if record.get("input_sha256") != current_input_sha256:
            return False, "stale checkpoint (source PDF changed)"
        if record.get("state") in TERMINAL_STATES:
            return True, f"already {record['state']} with matching input hash"
        return False, f"checkpoint state {record.get('state')} is not terminal"

    def all_records(self) -> dict[str, dict]:
        records = {}
        for path in sorted(self.dir.glob("CH-*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                records[record["chapter_id"]] = record
            except (json.JSONDecodeError, KeyError):
                continue
        return records
