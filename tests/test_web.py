"""Tests: web UI end-to-end on the real pipeline (Flask test client)."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

ROOT = Path(__file__).resolve().parent.parent


class TestWeb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        os.environ["SOP_MANUAL_DIR"] = str(ROOT / "manual")
        os.environ["SOP_OUT_DIR"] = str(tmp / "out")
        os.environ["SOP_CHECKPOINT_DIR"] = str(tmp / "checkpoints")
        os.environ["SOP_CORPUS_DIR"] = str(ROOT / "rag_corpus")
        os.environ["SOP_SCHEMA_PATH"] = str(ROOT / "schema" / "sop_chapter.schema.json")
        # Run history must stay in the temp folder too, or API runs in
        # these tests would pollute the project's runs/ directory.
        os.environ["SOP_RUNS_DIR"] = str(tmp / "runs")
        sys.path.insert(0, str(ROOT))
        import app as webapp
        cls.client = webapp.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_home_page(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"SOP Pipeline", res.data)

    def test_status_before_run(self):
        # Order-independent: earlier tests in this class may already have
        # run the pipeline into the shared temp dir, so assert shape only.
        res = self.client.get("/api/status")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(len(data["chapters"]), 5)
        self.assertEqual([c["chapter_id"] for c in data["chapters"]],
                         ["CH-01", "CH-02", "CH-03", "CH-04", "CH-05"])
        self.assertIn("publication", data)

    def test_run_generate_and_chapter_view(self):
        res = self.client.post("/api/run", json={"mode": "generate",
                                                 "chapter": "CH-01"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["exit_code"], 0)
        self.assertEqual(data["chapters"]["CH-01"]["state"], "GENERATED")
        res2 = self.client.get("/api/chapter/CH-01")
        self.assertEqual(res2.status_code, 200)
        chapter = res2.get_json()["chapter"]
        self.assertEqual(chapter["chapter_id"], "CH-01")
        self.assertEqual(chapter["title"],
                         "Scope, Definitions and Emergency Sequencing Rule")

    def test_run_both_and_publication(self):
        res = self.client.post("/api/run", json={"mode": "both"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["publication"]["publishable"])
        res2 = self.client.get("/api/publication")
        self.assertEqual(res2.status_code, 200)
        self.assertTrue(res2.get_json()["publishable"])

    def test_evidence_endpoint(self):
        res = self.client.get("/api/evidence/CH-03")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertFalse(data["abstained"])
        ids = [e["source_id"] for e in data["evidence"]]
        self.assertIn("TELEMANAS-14416", ids)
        self.assertIn("ERSS-112", ids)
        for entry in data["evidence"]:
            self.assertIn("url", entry)
            self.assertTrue(entry["url"].startswith("http"))

    def test_unknown_chapter_404(self):
        self.assertEqual(self.client.get("/api/chapter/CH-09").status_code, 404)
        self.assertEqual(self.client.get("/api/evidence/CH-09").status_code, 404)

    def test_bad_mode_400(self):
        res = self.client.post("/api/run", json={"mode": "explode"})
        self.assertEqual(res.status_code, 400)


if __name__ == "__main__":
    unittest.main()
