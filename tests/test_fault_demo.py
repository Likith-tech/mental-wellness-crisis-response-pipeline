"""Tests: the fault-injection demo runner (sop_pipeline.faults).

Each scenario is executed live against the real pipeline/RAG/audit code
in a temporary directory, and the runner must report that the fault was
detected as designed (passed=True means the system behaved correctly,
not that the fault "succeeded").
"""
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sop_pipeline.faults import FAULTS, run_fault

ROOT = Path(__file__).resolve().parent.parent


class TestFaultDemo(unittest.TestCase):
    def test_fault_catalogue_has_13(self):
        self.assertEqual(len(FAULTS), 13)
        self.assertEqual([f["id"] for f in FAULTS],
                         [f"{i:02d}" for i in range(1, 14)])
        for fault in FAULTS:
            self.assertTrue(fault["name"])
            self.assertTrue(fault["expected"])

    def test_unknown_fault_id(self):
        result = run_fault("99", ROOT)
        self.assertFalse(result["passed"])
        self.assertIn("99", result["actual"])

    def test_all_13_scenarios_detected(self):
        for fault in FAULTS:
            with self.subTest(fault=fault["id"]):
                result = run_fault(fault["id"], ROOT)
                self.assertTrue(result["passed"],
                                f"fault {fault['id']} ({fault['name']}): "
                                f"{result['actual']} | {result['detail']}")
                self.assertEqual(result["fault_id"], fault["id"])
                self.assertEqual(result["name"], fault["name"])
                self.assertTrue(result["expected"])
                self.assertTrue(result["actual"])


if __name__ == "__main__":
    unittest.main()
