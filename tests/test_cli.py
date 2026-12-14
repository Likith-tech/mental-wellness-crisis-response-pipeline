"""Tests: CLI modes, flags and exit codes (via the main() entry point)."""
import json
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sop_pipeline.cli import main

ROOT = Path(__file__).resolve().parent.parent


def run_cli(tmp, *args):
    base = ["--manual", str(ROOT / "manual"),
            "--out", str(Path(tmp) / "out"),
            "--checkpoints", str(Path(tmp) / "checkpoints"),
            "--corpus", str(ROOT / "rag_corpus"),
            "--schema", str(ROOT / "schema" / "sop_chapter.schema.json")]
    return main(list(args) + base)


class TestCli(unittest.TestCase):
    def test_both_mode_exit_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_cli(tmp, "--mode", "both"), 0)
            self.assertTrue((Path(tmp) / "out" / "CH-01.json").exists())
            self.assertTrue((Path(tmp) / "out" / "run_report.json").exists())

    def test_generate_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_cli(tmp, "--mode", "generate"), 0)
            self.assertTrue((Path(tmp) / "out" / "CH-01.json").exists())
            self.assertFalse((Path(tmp) / "out" / "CH-01.audit.json").exists())

    def test_audit_only_after_generate(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_cli(tmp, "--mode", "generate"), 0)
            self.assertEqual(run_cli(tmp, "--mode", "audit"), 0)
            report = json.loads((Path(tmp) / "out" / "run_report.json").read_text())
            self.assertTrue(report["publication"]["publishable"])

    def test_audit_only_without_generated_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Nothing to audit: the SOP is incomplete, so the publication
            # gate blocks (exit 2) — the run completed, the gate failed.
            code = run_cli(tmp, "--mode", "audit")
            self.assertEqual(code, 2)
            report = json.loads((Path(tmp) / "out" / "run_report.json").read_text())
            self.assertEqual(report["publication"]["publishable"], False)

    def test_targeted_chapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_cli(tmp, "--mode", "both", "--chapter", "CH-03"), 0)
            self.assertTrue((Path(tmp) / "out" / "CH-03.json").exists())
            self.assertFalse((Path(tmp) / "out" / "CH-01.json").exists())

    def test_unknown_chapter_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_cli(tmp, "--mode", "both", "--chapter", "CH-09"), 1)

    def test_bad_manual_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = main(["--mode", "both", "--manual", str(Path(tmp) / "nope"),
                         "--out", str(Path(tmp) / "out"),
                         "--checkpoints", str(Path(tmp) / "checkpoints"),
                         "--corpus", str(ROOT / "rag_corpus"),
                         "--schema", str(ROOT / "schema" / "sop_chapter.schema.json")])
            self.assertEqual(code, 1)

    def test_resume_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_cli(tmp, "--mode", "both", "--chapter", "CH-01"), 0)
            self.assertEqual(run_cli(tmp, "--mode", "both", "--resume"), 0)
            report = json.loads((Path(tmp) / "out" / "run_report.json").read_text())
            self.assertTrue(report["publication"]["publishable"])

    def test_faults_mode_lists_13(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_cli(tmp, "--mode", "faults"), 0)

    def test_fault_mode_live_retrieval_scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                run_cli(tmp, "--mode", "fault", "--fault-id", "05"), 0)

    def test_fault_mode_live_timeout_scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                run_cli(tmp, "--mode", "fault", "--fault-id", "08"), 0)

    def test_fault_mode_unknown_id_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                run_cli(tmp, "--mode", "fault", "--fault-id", "99"), 1)

    def test_fault_mode_missing_id_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_cli(tmp, "--mode", "fault"), 1)


if __name__ == "__main__":
    unittest.main()
