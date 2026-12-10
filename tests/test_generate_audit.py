"""Tests: generation, audit validators, scoring rubric, publication gate."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sop_pipeline.audit import AuditAgent, check_sequencing, check_static_sources
from sop_pipeline.generate import GenerateAgent
from sop_pipeline.ingest import ingest_chapter, list_chapters
from sop_pipeline.parse import parse_chapter
from sop_pipeline.pipeline import Pipeline
from sop_pipeline.providers import MockProvider
from sop_pipeline.rag import Corpus
from sop_pipeline.schema import is_valid, load_schema
from sop_pipeline.scoring import RUBRIC, publication_gate, score_chapter

ROOT = Path(__file__).resolve().parent.parent


def build_pipeline(tmp, **kwargs):
    return Pipeline(
        manual_dir=ROOT / "manual",
        out_dir=Path(tmp) / "out",
        checkpoint_dir=Path(tmp) / "checkpoints",
        corpus_dir=ROOT / "rag_corpus",
        schema_path=ROOT / "schema" / "sop_chapter.schema.json",
        **kwargs)


class TestGenerateAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = Corpus.load(ROOT / "rag_corpus")
        cls.schema = load_schema(ROOT / "schema" / "sop_chapter.schema.json")
        cls.audit_agent = AuditAgent(cls.schema, cls.corpus)
        cls.entries = {e["chapter_id"]: e for e in list_chapters(ROOT / "manual")}
        cls.parsed = {cid: parse_chapter(ingest_chapter(ROOT / "manual", e))
                      for cid, e in cls.entries.items()}
        cls.rule_order = cls.parsed["CH-01"]["rule_order"]

    def test_generation_schema_valid(self):
        agent = GenerateAgent(self.corpus, MockProvider(), run_id="test")
        for cid, parsed in self.parsed.items():
            result = agent.generate(parsed)
            valid, errors = is_valid(result["chapter"], self.schema)
            self.assertTrue(valid, f"{cid}: {errors}")

    def test_happy_path_audit_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            pipeline = build_pipeline(tmp)
            report = pipeline.run(mode="both")
            self.assertEqual(report["exit_code"], 0)
            self.assertTrue(report["publication"]["publishable"])
            for cid in ["CH-01", "CH-02", "CH-03", "CH-04", "CH-05"]:
                self.assertEqual(report["chapters"][cid]["state"], "PASSED")

    def test_rubric_totals_100(self):
        self.assertEqual(sum(w for _, w in RUBRIC), 100)

    def test_scoring_anchors(self):
        audit = {"chapter_id": "CH-01", "passed": True, "errors": [],
                 "warnings": [], "checks": {k: True for k, _ in RUBRIC}}
        score = score_chapter(audit, {"abstained": False,
                                      "evidence": [{"source_id": "X"}]})
        self.assertEqual(score["aggregate"], 100.0)
        audit_fail = dict(audit, passed=False,
                          errors=["evidence: no evidence entries"],
                          checks={k: True for k, _ in RUBRIC} |
                                 {"evidence_grounding": False})
        score_fail = score_chapter(audit_fail, {"abstained": True, "evidence": []})
        self.assertLess(score_fail["aggregate"], 100.0)
        self.assertFalse(score_fail["passed"])

    def test_publication_gate(self):
        good = [{"chapter_id": "CH-01", "aggregate": 90.0, "passed": True},
                {"chapter_id": "CH-02", "aggregate": 80.0, "passed": True}]
        self.assertTrue(publication_gate(good)["publishable"])
        bad = good + [{"chapter_id": "CH-03", "aggregate": 0.0, "passed": False}]
        gate = publication_gate(bad)
        self.assertFalse(gate["publishable"])
        self.assertIn("CH-03", gate["failed_chapters"])
        low = [{"chapter_id": "CH-01", "aggregate": 60.0, "passed": True}]
        self.assertFalse(publication_gate(low)["publishable"])

    def test_placeholder_audit_fails(self):
        agent = GenerateAgent(self.corpus, MockProvider(), run_id="test")
        result = agent.generate(self.parsed["CH-02"])
        chapter = result["chapter"]
        chapter["objective"] = "[TODO: fill in]"
        audit = self.audit_agent.audit(chapter, rule_order=self.rule_order)
        self.assertFalse(audit["passed"])
        self.assertTrue(any("placeholder" in e for e in audit["errors"]))

    def test_unsupported_claim_fails(self):
        agent = GenerateAgent(self.corpus, MockProvider(), run_id="test")
        result = agent.generate(self.parsed["CH-03"])
        chapter = result["chapter"]
        chapter["evidence"] = []
        audit = self.audit_agent.audit(chapter, rule_order=self.rule_order)
        self.assertFalse(audit["passed"])
        self.assertTrue(any("evidence" in e for e in audit["errors"]))

    def test_sequencing_check(self):
        ok, _ = check_sequencing(self.rule_order, self.parsed["CH-03"]["steps"])
        self.assertTrue(ok)
        bad_steps = [
            {"step_no": 1, "action": "Document the incident on template T-01."},
            {"step_no": 2, "action": "Call emergency services on 112."},
            {"step_no": 3, "action": "Stay with the person."},
            {"step_no": 4, "action": "Contact the on-call counsellor."},
        ]
        ok, msg = check_sequencing(self.rule_order, bad_steps)
        self.assertFalse(ok)
        self.assertIn("contradiction", msg)

    def test_static_sources_complete(self):
        ok, missing = check_static_sources(self.corpus)
        self.assertTrue(ok)
        self.assertEqual(missing, [])

    def test_audit_does_not_raise_on_bad_chapter(self):
        audit = self.audit_agent.audit({}, rule_order=self.rule_order)
        self.assertFalse(audit["passed"])
        self.assertTrue(audit["errors"])


if __name__ == "__main__":
    unittest.main()
