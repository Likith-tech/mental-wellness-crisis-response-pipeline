"""Run records: every pipeline run appends one timestamped JSON record to
runs/ (one file per run: runs/<run_id>.json). Records are the raw material
for the metrics command (Section 3D of the assessment: failure frequency
across 100 SOP runs) and for the compare command.

A run record is a small, stable summary of a run report — it never contains
chapter text, only states, scores, failure strings and versions. Records are
gitignored (they are local run history, not part of the submission).

Record shape:
  {
    "run_id": str, "timestamp": ISO-8601 UTC, "started_at": ISO-8601 UTC,
    "duration_seconds": float,
    "pipeline_version": str, "prompt_version": str, "manual_version": str,
    "mode": "generate|audit|both", "provider": str, "model": str,
    "source_versions": {source_id: version, ...},
    "publication": {"publishable": bool, "aggregate": float,
                    "failed_chapters": [str]},
    "static_sources_ok": bool, "exit_code": int,
    "chapters": {chapter_id: {
        "state": str, "stage_reached": str, "aggregate": float|None,
        "parameters": {param: score, ...},
        "hard_fails": [str], "first_failure_field": str|None,
        "duration_seconds": float,
        "repair_attempt": bool, "repair_outcome": "fixed|still_failing|
                                                  not_generated|null",
        "error": str|None
    }}
  }

stage_reached is where the chapter got to: "not_started", "generation",
"provider" (provider timed out), or "audit".
first_failure_field is the schema field (or check category) the first
hard-fail error points at, so metrics can group failures by field path.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

# Schema field names (from schema/sop_chapter.schema.json "required") plus
# the check categories an audit error can point at. Used to extract the
# field path a failure belongs to, from the audit error text.
_KNOWN_FIELDS = [
    "chapter_id", "title", "objective", "version", "source_pdf",
    "source_pages", "sections", "sop_steps", "risk_levels", "escalation",
    "resources", "prohibitions", "disclaimer", "evidence", "generated_by",
]
_CHECK_CATEGORIES = {
    "schema:": "schema",
    "evidence:": "evidence",
    "static sources:": "static_sources",
    "disclaimer": "disclaimer",
    "cross-chapter contradiction": "sop_steps",
    "missing emergency-sequence": "sop_steps",
    # The placeholder error names the placeholder text, not the field, so
    # it groups under its own category instead of a field name.
    "unresolved placeholders": "placeholder",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def extract_field_path(error: str) -> str | None:
    """Best-effort field path for one audit error string.

    Returns a schema field name when the error names one (e.g. the
    placeholder error lists the placeholder text, and the required-fields
    error lists "objective (empty)"), else a check category ("schema",
    "evidence", "static_sources", "disclaimer", "sop_steps"), else None.
    """
    if not error:
        return None
    lowered = error.lower()
    for prefix, category in _CHECK_CATEGORIES.items():
        if prefix in lowered:
            # A required-fields error names the field explicitly; prefer it.
            m = re.search(r"required fields missing or empty: ([a-z_]+)",
                          lowered)
            if m and m.group(1) in _KNOWN_FIELDS:
                return m.group(1)
            return category
    for field in _KNOWN_FIELDS:
        if re.search(rf"\b{re.escape(field)}\b", lowered):
            return field
    return None


def stage_reached(state: str, error: str | None) -> str:
    """Map a chapter's final state to the pipeline stage it reached."""
    if state in ("PASSED", "FAILED"):
        return "audit"
    if state == "GENERATED":
        return "generation"
    if state == "SKIPPED":
        if error and "provider error" in error.lower():
            return "provider"
        return "generation"
    return "not_started"


def build_run_record(report: dict, started_at: str, finished_at: str,
                     duration_seconds: float,
                     chapter_durations: dict[str, float],
                     repair_chapters: set[str],
                     source_versions: dict[str, str],
                     prompt_version: str, manual_version: str) -> dict:
    """Build the run record for one completed pipeline run report."""
    chapters: dict[str, dict] = {}
    for cid, chapter in report.get("chapters", {}).items():
        state = chapter.get("state", "?")
        error = chapter.get("error")
        score = chapter.get("score") or {}
        audit = chapter.get("audit") or {}
        hard_fails = list(audit.get("errors", []))
        if error and error not in hard_fails:
            hard_fails = hard_fails + [error]
        first_field = None
        for err in hard_fails:
            first_field = extract_field_path(err)
            if first_field:
                break
        repaired = cid in repair_chapters
        if repaired:
            if state == "PASSED":
                outcome = "fixed"
            elif state == "FAILED":
                outcome = "still_failing"
            else:
                outcome = "not_generated"
        else:
            outcome = None
        parameters = {}
        for name, param in (score.get("parameters") or {}).items():
            parameters[name] = param.get("score")
        chapters[cid] = {
            "state": state,
            "stage_reached": stage_reached(state, error),
            "aggregate": score.get("aggregate"),
            "parameters": parameters,
            "hard_fails": hard_fails,
            "first_failure_field": first_field,
            "duration_seconds": round(chapter_durations.get(cid, 0.0), 3),
            "repair_attempt": repaired,
            "repair_outcome": outcome,
            "error": error,
        }
    pub = report.get("publication", {})
    return {
        "run_id": report.get("run_id", "?"),
        "timestamp": finished_at,
        "started_at": started_at,
        "duration_seconds": round(duration_seconds, 3),
        "pipeline_version": report.get("pipeline_version", "?"),
        "prompt_version": prompt_version,
        "manual_version": manual_version,
        "mode": report.get("mode", "?"),
        "provider": report.get("provider", "?"),
        "model": report.get("model", "?"),
        "source_versions": dict(source_versions),
        "publication": {
            "publishable": bool(pub.get("publishable", False)),
            "aggregate": pub.get("aggregate", 0.0),
            "failed_chapters": list(pub.get("failed_chapters", [])),
        },
        "static_sources_ok": bool(report.get("static_sources_ok", False)),
        "exit_code": report.get("exit_code", 0),
        "chapters": chapters,
    }


def save_run_record(runs_dir: str | Path, record: dict) -> Path:
    """Append one run record as runs/<run_id>.json. Returns the path."""
    runs_dir = Path(runs_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)
    path = runs_dir / f"{record['run_id']}.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True),
                    encoding="utf-8")
    return path


def load_run_records(runs_dir: str | Path) -> list[dict]:
    """Load all run records, oldest first. Skips unreadable files."""
    runs_dir = Path(runs_dir)
    records = []
    if not runs_dir.is_dir():
        return records
    for path in sorted(runs_dir.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(record, dict) and "run_id" in record:
            records.append(record)
    records.sort(key=lambda r: (r.get("timestamp", ""), r.get("run_id", "")))
    return records


def load_run_record(runs_dir: str | Path, run_id: str) -> dict | None:
    """Load one run record by id; a unique prefix of the id also matches."""
    runs_dir = Path(runs_dir)
    exact = runs_dir / f"{run_id}.json"
    if exact.is_file():
        try:
            return json.loads(exact.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
    matches = [r for r in load_run_records(runs_dir)
               if r.get("run_id", "").startswith(run_id)]
    if len(matches) == 1:
        return matches[0]
    return None
