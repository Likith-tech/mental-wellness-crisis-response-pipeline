"""Tests: run records (runlog) and Section 3D metrics + run comparison.

Metrics are tested with synthetic run records (fast, deterministic) plus
one integration test that a real pipeline run writes a record.
"""
import json
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sop_pipeline.metrics import compare_runs, format_metrics, summarize
from sop_pipeline.runlog import (
    build_run_record,
    extract_field_path,
    load_run_record,
    load_run_records,
    save_run_record,
    stage_reached,
)

ROOT = Path(__file__).resolve().parent.parent


def chapter(state="PASSED", aggregate=100.0, field=None, repair=False,
            outcome=None, stage="audit", error=None):
    return {
        "state": state, "stage_reached": stage, "aggregate": aggregate,
        "parameters": {"schema_conformance": 100.0},
        "hard_fails": [f"evidence: no evidence entries"] if field else [],
        "first_failure_field": field,
        "duration_seconds": 0.1, "repair_attempt": repair,
        "repair_outcome": outcome, "error": error,
    }


def record(run_id, timestamp, publishable=True, aggregate=100.0,
           chapters=None, prompt_version="1.0.0", provider="mock",
           model="mock-deterministic-v1"):
    return {
        "run_id": run_id, "timestamp": timestamp,
        "started_at": timestamp, "duration_seconds": 1.0,
        "pipeline_version": "1.0.0", "prompt_version": prompt_version,
        "manual_version": "1.0.0", "mode": "both",
        "provider": provider, "model": model,
        "source_versions": {"MHCA-2017-S18": "2017", "WHO-SUICIDE-2026": "2026-11-03"},
        "publication": {"publishable": publishable, "aggregate": aggregate,
                        "failed_chapters": [] if publishable else ["CH-02"]},
        "static_sources_ok": True, "exit_code": 0 if publishable else 2,
        "chapters": chapters or {},
    }


class TestExtractFieldPath(unittest.TestCase):
    def test_required_field_named(self):
        self.assertEqual(
            extract_field_path("required fields missing or empty: objective (empty)"),
            "objective")

    def test_placeholder_category(self):
        # The placeholder error names the placeholder text, not the field,
        # so it groups under the "placeholder" category.
        self.assertEqual(
            extract_field_path("unresolved placeholders in required fields: [TODO]"),
            "placeholder")

    def test_evidence_category(self):
        self.assertEqual(
            extract_field_path("evidence: evidence[0]: source superseded"),
            "evidence")

    def test_contradiction_category(self):
        self.assertEqual(
            extract_field_path("cross-chapter contradiction: CH-03 step order wrong"),
            "sop_steps")

    def test_unknown(self):
        self.assertIsNone(extract_field_path("something entirely different"))


class TestStageReached(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(stage_reached("PASSED", None), "audit")
        self.assertEqual(stage_reached("FAILED", None), "audit")
        self.assertEqual(stage_reached("GENERATED", None), "generation")
        self.assertEqual(stage_reached("SKIPPED", "provider error: timeout"), "provider")
        self.assertEqual(stage_reached("SKIPPED", "no generated chapter JSON"), "generation")
        self.assertEqual(stage_reached("NOT_STARTED", None), "not_started")


class TestSummarize(unittest.TestCase):
    def setUp(self):
        self.records = [
            record("aaa", "2026-12-10T10:00:00+00:00", publishable=True,
                   chapters={"CH-01": chapter(), "CH-02": chapter()}),
            record("bbb", "2026-12-10T10:05:00+00:00", publishable=False,
                   aggregate=80.0,
                   chapters={"CH-01": chapter(),
                             "CH-02": chapter(state="FAILED", aggregate=60.0,
                                              field="objective")}),
            record("ccc", "2026-12-10T10:10:00+00:00", publishable=True,
                   chapters={"CH-01": chapter(),
                             "CH-02": chapter(repair=True, outcome="fixed")}),
        ]

    def test_empty_input(self):
        summary = summarize([])
        self.assertEqual(summary["total_runs"], 0)
        self.assertEqual(summary["publication_rate"], 0.0)
        self.assertIsNone(summary["runs_to_first_publish"])
        self.assertEqual(summary["by_chapter"], {})

    def test_publication_rate_and_time_to_publish(self):
        summary = summarize(self.records)
        self.assertEqual(summary["total_runs"], 3)
        self.assertEqual(summary["publishable_runs"], 2)
        self.assertAlmostEqual(summary["publication_rate"], 0.667, places=2)
        self.assertEqual(summary["runs_to_first_publish"], 1)
        self.assertEqual(summary["time_to_publish_seconds"], 0.0)

    def test_time_to_publish_when_first_run_fails(self):
        summary = summarize(self.records[1:])
        self.assertEqual(summary["runs_to_first_publish"], 2)
        self.assertEqual(summary["time_to_publish_seconds"], 300.0)

    def test_by_chapter(self):
        summary = summarize(self.records)
        ch02 = summary["by_chapter"]["CH-02"]
        self.assertEqual(ch02["runs"], 3)
        self.assertEqual(ch02["failed"], 1)
        self.assertAlmostEqual(ch02["fail_rate"], 0.333, places=2)
        self.assertAlmostEqual(ch02["avg_score"], 86.67, places=1)
        self.assertEqual(ch02["repair_attempts"], 1)
        self.assertEqual(ch02["repairs_fixed"], 1)

    def test_by_field_path(self):
        summary = summarize(self.records)
        self.assertEqual(summary["by_field_path"]["objective"]["failures"], 1)
        self.assertEqual(summary["by_field_path"]["objective"]["chapters"], ["CH-02"])

    def test_by_prompt_version_and_provider(self):
        summary = summarize(self.records)
        pv = summary["by_prompt_version"]["1.0.0"]
        self.assertEqual(pv["runs"], 3)
        self.assertEqual(pv["failures"], 1)
        prov = summary["by_provider"]["mock/mock-deterministic-v1"]
        self.assertEqual(prov["runs"], 3)
        self.assertEqual(prov["failures"], 1)

    def test_by_stage_and_repairs(self):
        summary = summarize(self.records)
        self.assertEqual(summary["by_stage"]["audit"]["reached"], 6)
        self.assertEqual(summary["by_stage"]["audit"]["failures"], 1)
        self.assertEqual(summary["repair_attempts"], 1)
        self.assertEqual(summary["repairs_fixed"], 1)
        self.assertEqual(summary["repairs_still_failing"], 0)

    def test_source_versions(self):
        summary = summarize(self.records)
        self.assertEqual(summary["source_versions"]["MHCA-2017-S18"], ["2017"])
        self.assertEqual(summary["source_versions"]["WHO-SUICIDE-2026"], ["2026-11-03"])

    def test_format_metrics_runs(self):
        text = format_metrics(summarize(self.records))
        self.assertIn("Runs analysed: 3", text)
        self.assertIn("Publication rate: 2/3", text)
        self.assertIn("CH-02", text)
        self.assertIn("objective", text)


class TestCompare(unittest.TestCase):
    def test_score_delta_and_status_change(self):
        a = record("aaa", "2026-12-10T10:00:00+00:00",
                   chapters={"CH-01": chapter(), "CH-02": chapter()})
        b = record("bbb", "2026-12-10T10:05:00+00:00", publishable=False,
                   aggregate=80.0,
                   chapters={"CH-01": chapter(),
                             "CH-02": chapter(state="FAILED", aggregate=60.0)})
        comp = compare_runs(a, b)
        self.assertEqual(comp["run_a"], "aaa")
        self.assertEqual(comp["run_b"], "bbb")
        self.assertTrue(comp["publication_change"])
        self.assertEqual(comp["aggregate_delta"], -20.0)
        ch02 = [c for c in comp["chapters"] if c["chapter_id"] == "CH-02"][0]
        self.assertTrue(ch02["status_change"])
        self.assertEqual(ch02["delta"], -40.0)
        ch01 = [c for c in comp["chapters"] if c["chapter_id"] == "CH-01"][0]
        self.assertFalse(ch01["status_change"])
        self.assertEqual(ch01["delta"], 0.0)

    def test_missing_chapter_in_one_run(self):
        a = record("aaa", "2026-12-10T10:00:00+00:00",
                   chapters={"CH-01": chapter(), "CH-02": chapter()})
        b = record("bbb", "2026-12-10T10:05:00+00:00",
                   chapters={"CH-02": chapter()})
        comp = compare_runs(a, b)
        ch01 = [c for c in comp["chapters"] if c["chapter_id"] == "CH-01"][0]
        self.assertIsNone(ch01["state_b"])
        self.assertIsNone(ch01["delta"])
        self.assertTrue(ch01["status_change"])


class TestRunRecordRoundTrip(unittest.TestCase):
    def test_save_load_and_prefix_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            rec = record("abcdef123456", "2026-12-10T10:00:00+00:00",
                         chapters={"CH-01": chapter()})
            path = save_run_record(runs_dir, rec)
            self.assertTrue(path.is_file())
            self.assertEqual(load_run_records(runs_dir)[0]["run_id"], "abcdef123456")
            self.assertEqual(load_run_record(runs_dir, "abcdef123456")["run_id"],
                             "abcdef123456")
            self.assertEqual(load_run_record(runs_dir, "abc")["run_id"],
                             "abcdef123456")  # unique prefix
            self.assertIsNone(load_run_record(runs_dir, "zzz"))

    def test_build_run_record_from_real_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            from sop_pipeline.pipeline import Pipeline
            pipeline = Pipeline(
                manual_dir=ROOT / "manual",
                out_dir=Path(tmp) / "out",
                checkpoint_dir=Path(tmp) / "checkpoints",
                corpus_dir=ROOT / "rag_corpus",
                schema_path=ROOT / "schema" / "sop_chapter.schema.json",
                runs_dir=Path(tmp) / "runs",
            )
            report = pipeline.run(mode="both", chapter_filter="CH-01")
            records = load_run_records(Path(tmp) / "runs")
            self.assertEqual(len(records), 1)
            rec = records[0]
            self.assertEqual(rec["run_id"], report["run_id"])
            self.assertEqual(rec["chapters"]["CH-01"]["state"], "PASSED")
            self.assertEqual(rec["chapters"]["CH-01"]["aggregate"], 100.0)
            self.assertEqual(rec["chapters"]["CH-01"]["stage_reached"], "audit")
            self.assertTrue(rec["publication"]["publishable"])
            self.assertEqual(rec["prompt_version"], "1.0.0")
            self.assertIn("MHCA-2017-S18", rec["source_versions"])
            self.assertEqual(report["run_record"],
                             str(Path(tmp) / "runs" / f"{report['run_id']}.json"))


if __name__ == "__main__":
    unittest.main()
