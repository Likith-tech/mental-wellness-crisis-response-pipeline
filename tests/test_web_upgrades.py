"""Tests: upgraded web UI endpoints (run history, metrics, compare,
fault demo, downloads, evidence provenance). Flask test client."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent.parent


class TestWebUpgrades(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        import app as webapp
        # Point the already-imported app at this test's own temp folders.
        webapp.MANUAL_DIR = str(ROOT / "manual")
        webapp.OUT_DIR = str(tmp / "out")
        webapp.CHECKPOINT_DIR = str(tmp / "checkpoints")
        webapp.CORPUS_DIR = str(ROOT / "rag_corpus")
        webapp.SCHEMA_PATH = str(ROOT / "schema" / "sop_chapter.schema.json")
        webapp.RUNS_DIR = str(tmp / "runs")
        cls.webapp = webapp
        cls.client = webapp.app.test_client()
        # One full run so history/metrics/downloads have data.
        res = cls.client.post("/api/run", json={"mode": "both"})
        assert res.status_code == 200, res.get_json()
        cls.run_id = res.get_json()["run_id"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_home_page_has_new_sections(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Fault-injection demo", res.data)
        self.assertIn(b"Run history", res.data)
        self.assertIn(b"Rubric scores", res.data)

    def test_runs_endpoint(self):
        res = self.client.get("/api/runs")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertGreaterEqual(data["count"], 1)
        ids = [r["run_id"] for r in data["runs"]]
        self.assertIn(self.run_id, ids)
        self.assertTrue(all(r["publication"]["publishable"]
                            for r in data["runs"]))

    def test_one_run_endpoint(self):
        res = self.client.get(f"/api/runs/{self.run_id}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["run_id"], self.run_id)
        self.assertEqual(self.client.get("/api/runs/nope123").status_code, 404)

    def test_metrics_endpoint(self):
        res = self.client.get("/api/metrics")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertGreaterEqual(data["total_runs"], 1)
        self.assertIn("by_chapter", data)
        self.assertIn("CH-01", data["by_chapter"])
        self.assertIn("publication_rate", data)
        self.assertIn("by_field_path", data)

    def test_compare_endpoint(self):
        # Second run (targeted repair) so there are two records to compare.
        res = self.client.post("/api/run",
                               json={"mode": "both", "chapter": "CH-03",
                                     "force": True})
        self.assertEqual(res.status_code, 200)
        other_id = res.get_json()["run_id"]
        res = self.client.get(
            f"/api/compare?run_a={self.run_id}&run_b={other_id}")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["run_a"], self.run_id)
        self.assertEqual(data["run_b"], other_id)
        self.assertEqual(len(data["chapters"]), 5)
        ch03 = [c for c in data["chapters"]
                if c["chapter_id"] == "CH-03"][0]
        self.assertEqual(ch03["delta"], 0.0)
        self.assertEqual(self.client.get("/api/compare").status_code, 400)
        self.assertEqual(
            self.client.get(f"/api/compare?run_a=nope&run_b={other_id}")
            .status_code, 404)

    def test_faults_catalogue_endpoint(self):
        res = self.client.get("/api/faults")
        self.assertEqual(res.status_code, 200)
        faults = res.get_json()["faults"]
        self.assertEqual(len(faults), 13)
        self.assertEqual(faults[0]["id"], "01")
        self.assertEqual(faults[-1]["id"], "13")

    def test_fault_run_live(self):
        res = self.client.post("/api/fault", json={"fault_id": "05"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["passed"])
        self.assertEqual(data["fault_id"], "05")
        self.assertTrue(data["expected"])
        self.assertTrue(data["actual"])

    def test_fault_run_pipeline_scenario(self):
        res = self.client.post("/api/fault", json={"fault_id": "13"})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["passed"])

    def test_fault_unknown_id(self):
        res = self.client.post("/api/fault", json={"fault_id": "99"})
        self.assertEqual(res.status_code, 400)
        self.assertFalse(res.get_json()["passed"])

    def test_download_chapter_json(self):
        res = self.client.get("/api/download/chapter/CH-01")
        self.assertEqual(res.status_code, 200)
        self.assertIn("attachment", res.headers.get("Content-Disposition", ""))
        data = json.loads(res.data)
        self.assertEqual(data["chapter_id"], "CH-01")
        self.assertEqual(
            self.client.get("/api/download/chapter/CH-09").status_code, 404)

    def test_download_run_report(self):
        res = self.client.get("/api/download/report")
        self.assertEqual(res.status_code, 200)
        self.assertIn("attachment", res.headers.get("Content-Disposition", ""))
        data = json.loads(res.data)
        # run_report.json is overwritten by every run, so it holds the
        # latest run's id (which may be a later test's run, not setUp's).
        self.assertIn("run_id", data)
        self.assertTrue(data["publication"]["publishable"])

    def test_evidence_has_provenance(self):
        res = self.client.get("/api/evidence/CH-03")
        self.assertEqual(res.status_code, 200)
        for entry in res.get_json()["evidence"]:
            self.assertIn("title", entry)
            self.assertIn("date", entry)
            self.assertTrue(entry["date"])
            self.assertIn("provision", entry)
            self.assertTrue(entry["url"].startswith("http"))


if __name__ == "__main__":
    unittest.main()
