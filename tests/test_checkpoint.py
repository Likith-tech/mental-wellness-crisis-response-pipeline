"""Tests: checkpoint state machine, idempotency, staleness, resume."""
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sop_pipeline.checkpoint import CheckpointStore, hash_json

ROOT = Path(__file__).resolve().parent.parent


class TestCheckpoints(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = CheckpointStore(Path(self.tmp.name) / "checkpoints")

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_and_load(self):
        record = self.store.save("CH-01", "PASSED", "a" * 64,
                                 output_sha256="b" * 64, run_id="r1", score=100.0)
        loaded = self.store.load("CH-01")
        self.assertEqual(loaded["state"], "PASSED")
        self.assertEqual(loaded["score"], 100.0)
        self.assertEqual(loaded["run_id"], "r1")

    def test_missing_checkpoint(self):
        self.assertIsNone(self.store.load("CH-99"))

    def test_idempotent_skip(self):
        self.store.save("CH-01", "PASSED", "a" * 64)
        skip, reason = self.store.should_skip("CH-01", "a" * 64)
        self.assertTrue(skip)
        self.assertIn("PASSED", reason)
        skip, _ = self.store.should_skip("CH-01", "a" * 64, force=True)
        self.assertFalse(skip)

    def test_stale_detection(self):
        self.store.save("CH-01", "PASSED", "a" * 64)
        self.assertTrue(self.store.is_stale("CH-01", "c" * 64))
        self.assertFalse(self.store.is_stale("CH-01", "a" * 64))
        skip, reason = self.store.should_skip("CH-01", "c" * 64)
        self.assertFalse(skip)
        self.assertIn("stale", reason)

    def test_non_terminal_not_skipped(self):
        self.store.save("CH-02", "GENERATED", "a" * 64)
        skip, _ = self.store.should_skip("CH-02", "a" * 64)
        self.assertFalse(skip)

    def test_hash_json_deterministic(self):
        self.assertEqual(hash_json({"b": 1, "a": 2}), hash_json({"a": 2, "b": 1}))
        self.assertNotEqual(hash_json({"a": 1}), hash_json({"a": 2}))

    def test_resume_skips_completed(self):
        from sop_pipeline.pipeline import Pipeline
        tmp = Path(self.tmp.name)
        pipeline = Pipeline(
            manual_dir=ROOT / "manual", out_dir=tmp / "out",
            checkpoint_dir=tmp / "checkpoints",
            corpus_dir=ROOT / "rag_corpus",
            schema_path=ROOT / "schema" / "sop_chapter.schema.json")
        first = pipeline.run(mode="both", chapter_filter="CH-01")
        self.assertEqual(first["chapters"]["CH-01"]["state"], "PASSED")
        pipeline2 = Pipeline(
            manual_dir=ROOT / "manual", out_dir=tmp / "out",
            checkpoint_dir=tmp / "checkpoints",
            corpus_dir=ROOT / "rag_corpus",
            schema_path=ROOT / "schema" / "sop_chapter.schema.json")
        second = pipeline2.run(mode="both", resume=True)
        self.assertEqual(second["chapters"]["CH-01"]["state"], "PASSED")
        self.assertIn("already PASSED", second["chapters"]["CH-01"]["skipped_reason"])
        self.assertEqual(second["exit_code"], 0)


if __name__ == "__main__":
    unittest.main()
