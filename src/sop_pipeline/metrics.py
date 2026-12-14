"""Metrics across SOP runs (assessment Section 3D) and run comparison.

`summarize(records)` aggregates timestamped run records (see runlog.py)
into the failure frequencies Section 3D asks for: by chapter, by field
path, by prompt version, by model/provider, by stage, repair outcomes,
source versions, publication rate and time-to-publish.

`compare_runs(a, b)` diffs two run records: per-chapter score deltas and
status changes, plus the publication change.

All functions are pure (no I/O) so they are easy to test with synthetic
run records. The CLI formats the summary as text; the web UI serves the
same summary as JSON.
"""
from __future__ import annotations

from datetime import datetime


def _parse_ts(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _chapter_entries(records: list[dict]):
    """Yield (record, chapter_id, chapter) for every chapter in every run."""
    for record in records:
        for cid, chapter in (record.get("chapters") or {}).items():
            yield record, cid, chapter


def summarize(records: list[dict]) -> dict:
    """Aggregate run records into Section 3D metrics. Empty input gives
    zeroed counters (never an exception)."""
    total_runs = len(records)
    publishable_runs = sum(
        1 for r in records if (r.get("publication") or {}).get("publishable"))
    publication_rate = (publishable_runs / total_runs) if total_runs else 0.0

    # Time-to-publish: wall-clock time and run count from the first run to
    # the first publishable run. None when nothing has published yet.
    time_to_publish_seconds = None
    runs_to_first_publish = None
    if records and total_runs:
        first_ts = _parse_ts(records[0].get("timestamp", ""))
        for i, record in enumerate(records):
            if (record.get("publication") or {}).get("publishable"):
                runs_to_first_publish = i + 1
                ts = _parse_ts(record.get("timestamp", ""))
                if first_ts is not None and ts is not None:
                    time_to_publish_seconds = round(
                        (ts - first_ts).total_seconds(), 1)
                break

    by_chapter: dict[str, dict] = {}
    by_field_path: dict[str, dict] = {}
    by_prompt_version: dict[str, dict] = {}
    by_provider: dict[str, dict] = {}
    by_stage: dict[str, dict] = {}
    source_versions: dict[str, set] = {}
    repair_attempts = 0
    repairs_fixed = 0
    repairs_still_failing = 0
    repairs_not_generated = 0

    for record in records:
        pv = record.get("prompt_version", "?")
        pv_entry = by_prompt_version.setdefault(
            pv, {"runs": 0, "failures": 0, "aggregate_sum": 0.0,
                 "aggregate_count": 0})
        pv_entry["runs"] += 1
        pub = record.get("publication") or {}
        if isinstance(pub.get("aggregate"), (int, float)):
            pv_entry["aggregate_sum"] += pub["aggregate"]
            pv_entry["aggregate_count"] += 1

        prov_key = f"{record.get('provider', '?')}/{record.get('model', '?')}"
        prov_entry = by_provider.setdefault(
            prov_key, {"runs": 0, "failures": 0, "aggregate_sum": 0.0,
                       "aggregate_count": 0})
        prov_entry["runs"] += 1
        if isinstance(pub.get("aggregate"), (int, float)):
            prov_entry["aggregate_sum"] += pub["aggregate"]
            prov_entry["aggregate_count"] += 1

        for source_id, version in (record.get("source_versions") or {}).items():
            source_versions.setdefault(source_id, set()).add(str(version))

    for record, cid, chapter in _chapter_entries(records):
        entry = by_chapter.setdefault(
            cid, {"runs": 0, "passed": 0, "failed": 0, "skipped": 0,
                  "aggregate_sum": 0.0, "aggregate_count": 0,
                  "repair_attempts": 0, "repairs_fixed": 0,
                  "repairs_still_failing": 0})
        entry["runs"] += 1
        state = chapter.get("state", "?")
        if state == "PASSED":
            entry["passed"] += 1
        elif state == "FAILED":
            entry["failed"] += 1
        else:
            entry["skipped"] += 1
        agg = chapter.get("aggregate")
        if isinstance(agg, (int, float)):
            entry["aggregate_sum"] += agg
            entry["aggregate_count"] += 1
        if chapter.get("repair_attempt"):
            entry["repair_attempts"] += 1
            repair_attempts += 1
            outcome = chapter.get("repair_outcome")
            if outcome == "fixed":
                entry["repairs_fixed"] += 1
                repairs_fixed += 1
            elif outcome == "still_failing":
                entry["repairs_still_failing"] += 1
                repairs_still_failing += 1
            elif outcome == "not_generated":
                repairs_not_generated += 1

        stage = chapter.get("stage_reached", "?")
        stage_entry = by_stage.setdefault(
            stage, {"reached": 0, "failures": 0})
        stage_entry["reached"] += 1
        if state == "FAILED":
            stage_entry["failures"] += 1
            field = chapter.get("first_failure_field") or "unknown"
            field_entry = by_field_path.setdefault(
                field, {"failures": 0, "chapters": set()})
            field_entry["failures"] += 1
            field_entry["chapters"].add(cid)

    for entry in by_chapter.values():
        entry["fail_rate"] = round(
            entry["failed"] / entry["runs"], 3) if entry["runs"] else 0.0
        entry["avg_score"] = round(
            entry["aggregate_sum"] / entry["aggregate_count"], 2
        ) if entry["aggregate_count"] else None
        del entry["aggregate_sum"], entry["aggregate_count"]
    for entry in list(by_prompt_version.values()) + list(by_provider.values()):
        runs = entry["runs"]
        entry["fail_rate"] = None  # filled below from chapter failures
        entry["avg_aggregate"] = round(
            entry["aggregate_sum"] / entry["aggregate_count"], 2
        ) if entry["aggregate_count"] else None
        del entry["aggregate_sum"], entry["aggregate_count"]
    # Failures per prompt version / provider, from chapter failures.
    for record in records:
        pv = record.get("prompt_version", "?")
        prov_key = f"{record.get('provider', '?')}/{record.get('model', '?')}"
        fails = sum(1 for c in (record.get("chapters") or {}).values()
                    if c.get("state") == "FAILED")
        by_prompt_version[pv]["failures"] = (
            by_prompt_version[pv].get("failures", 0) + fails)
        by_provider[prov_key]["failures"] = (
            by_provider[prov_key].get("failures", 0) + fails)
    for entry in list(by_prompt_version.values()) + list(by_provider.values()):
        runs = entry["runs"]
        entry["fail_rate"] = round(
            entry["failures"] / runs, 3) if runs else 0.0

    return {
        "total_runs": total_runs,
        "publishable_runs": publishable_runs,
        "publication_rate": round(publication_rate, 3),
        "runs_to_first_publish": runs_to_first_publish,
        "time_to_publish_seconds": time_to_publish_seconds,
        "by_chapter": by_chapter,
        "by_field_path": {
            field: {"failures": v["failures"],
                    "chapters": sorted(v["chapters"])}
            for field, v in sorted(by_field_path.items(),
                                   key=lambda kv: -kv[1]["failures"])},
        "by_prompt_version": by_prompt_version,
        "by_provider": by_provider,
        "by_stage": by_stage,
        "source_versions": {k: sorted(v) for k, v in sorted(source_versions.items())},
        "repair_attempts": repair_attempts,
        "repairs_fixed": repairs_fixed,
        "repairs_still_failing": repairs_still_failing,
        "repairs_not_generated": repairs_not_generated,
    }


def format_metrics(summary: dict) -> str:
    """Human-readable text rendering of summarize() output."""
    lines = [f"Runs analysed: {summary['total_runs']}"]
    lines.append(
        f"Publication rate: {summary['publishable_runs']}/"
        f"{summary['total_runs']} "
        f"({summary['publication_rate'] * 100:.1f}%)")
    if summary["runs_to_first_publish"] is not None:
        lines.append(
            f"Time to first publish: {summary['runs_to_first_publish']} run(s)"
            + (f", {summary['time_to_publish_seconds']}s wall-clock"
               if summary["time_to_publish_seconds"] is not None else ""))
    else:
        lines.append("Time to first publish: not published yet")
    lines.append("")
    lines.append("Failure frequency by chapter:")
    if not summary["by_chapter"]:
        lines.append("  (no chapter data)")
    for cid, entry in sorted(summary["by_chapter"].items()):
        lines.append(
            f"  {cid}: {entry['failed']} failed / {entry['runs']} runs "
            f"({entry['fail_rate'] * 100:.1f}%), avg score "
            f"{entry['avg_score']}, repairs: {entry['repair_attempts']} "
            f"attempted, {entry['repairs_fixed']} fixed")
    lines.append("")
    lines.append("Failure frequency by field path:")
    if not summary["by_field_path"]:
        lines.append("  (no failures recorded)")
    for field, entry in summary["by_field_path"].items():
        lines.append(f"  {field}: {entry['failures']} failure(s) in "
                     f"{', '.join(entry['chapters'])}")
    lines.append("")
    lines.append("Failure frequency by prompt version:")
    for version, entry in sorted(summary["by_prompt_version"].items()):
        lines.append(f"  {version}: {entry['failures']} failure(s) / "
                     f"{entry['runs']} run(s), avg aggregate "
                     f"{entry['avg_aggregate']}")
    lines.append("")
    lines.append("Failure frequency by model/provider:")
    for key, entry in sorted(summary["by_provider"].items()):
        lines.append(f"  {key}: {entry['failures']} failure(s) / "
                     f"{entry['runs']} run(s), avg aggregate "
                     f"{entry['avg_aggregate']}")
    lines.append("")
    lines.append("Failures by stage reached:")
    for stage, entry in sorted(summary["by_stage"].items()):
        lines.append(f"  {stage}: reached {entry['reached']} time(s), "
                     f"{entry['failures']} failure(s)")
    lines.append("")
    lines.append(
        f"Repair attempts: {summary['repair_attempts']} "
        f"({summary['repairs_fixed']} fixed, "
        f"{summary['repairs_still_failing']} still failing, "
        f"{summary['repairs_not_generated']} not generated)")
    lines.append("")
    lines.append("Source versions seen across runs:")
    if not summary["source_versions"]:
        lines.append("  (none recorded)")
    for source_id, versions in summary["source_versions"].items():
        lines.append(f"  {source_id}: {', '.join(versions)}")
    return "\n".join(lines)


def compare_runs(a: dict, b: dict) -> dict:
    """Diff two run records: per-chapter score deltas and status changes."""
    chapters = []
    all_ids = sorted(set(a.get("chapters", {})) | set(b.get("chapters", {})))
    for cid in all_ids:
        ca = (a.get("chapters") or {}).get(cid, {})
        cb = (b.get("chapters") or {}).get(cid, {})
        agg_a = ca.get("aggregate")
        agg_b = cb.get("aggregate")
        delta = None
        if isinstance(agg_a, (int, float)) and isinstance(agg_b, (int, float)):
            delta = round(agg_b - agg_a, 2)
        state_a = ca.get("state")
        state_b = cb.get("state")
        chapters.append({
            "chapter_id": cid,
            "state_a": state_a,
            "state_b": state_b,
            "status_change": state_a != state_b,
            "aggregate_a": agg_a,
            "aggregate_b": agg_b,
            "delta": delta,
        })
    pub_a = (a.get("publication") or {}).get("publishable")
    pub_b = (b.get("publication") or {}).get("publishable")
    agg_a = (a.get("publication") or {}).get("aggregate")
    agg_b = (b.get("publication") or {}).get("aggregate")
    return {
        "run_a": a.get("run_id"),
        "run_b": b.get("run_id"),
        "timestamp_a": a.get("timestamp"),
        "timestamp_b": b.get("timestamp"),
        "publication_a": pub_a,
        "publication_b": pub_b,
        "publication_change": pub_a != pub_b,
        "aggregate_a": agg_a,
        "aggregate_b": agg_b,
        "aggregate_delta": (round(agg_b - agg_a, 2)
                            if isinstance(agg_a, (int, float))
                            and isinstance(agg_b, (int, float)) else None),
        "chapters": chapters,
    }


def format_comparison(comp: dict) -> str:
    """Human-readable text rendering of compare_runs() output."""
    lines = [f"Compare {comp['run_a']} ({comp['timestamp_a']}) "
             f"-> {comp['run_b']} ({comp['timestamp_b']})"]
    lines.append(
        f"Publication: {comp['publication_a']} -> {comp['publication_b']}"
        + ("  (CHANGED)" if comp["publication_change"] else ""))
    lines.append(
        f"Aggregate: {comp['aggregate_a']} -> {comp['aggregate_b']} "
        f"(delta {comp['aggregate_delta']})")
    lines.append("")
    lines.append("Per-chapter:")
    for c in comp["chapters"]:
        state_a = c["state_a"] if c["state_a"] is not None else "not in run"
        state_b = c["state_b"] if c["state_b"] is not None else "not in run"
        change = "  <-- STATUS CHANGE" if c["status_change"] else ""
        lines.append(
            f"  {c['chapter_id']}: {state_a} ({c['aggregate_a']}) -> "
            f"{state_b} ({c['aggregate_b']}), delta {c['delta']}{change}")
    return "\n".join(lines)
