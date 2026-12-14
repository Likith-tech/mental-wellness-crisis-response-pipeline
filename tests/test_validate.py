"""Tests: manual validation mode (--mode validate)."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sop_pipeline.validate import validate_manual

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "schema" / "sop_chapter.schema.json"


def _check_names(result):
    return {c["name"]: c["ok"] for c in result["checks"]}


class TestValidate(unittest.TestCase):
    def test_valid_manual_passes(self):
        result = validate_manual(ROOT / "manual", SCHEMA)
        self.assertTrue(result["ok"], result["checks"])
        self.assertTrue(all(c["ok"] for c in result["checks"]))
        names = _check_names(result)
        self.assertTrue(names["manifest loads"])
        self.assertTrue(names["CH-01: printed title matches manifest"])
        self.assertTrue(names["CH-03: manifest hash matches"])
        self.assertTrue(names["schema declares required fields"])

    def test_missing_pdf_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            manual = Path(tmp) / "manual"
            shutil.copytree(ROOT / "manual", manual)
            (manual / "CH-02-identification-and-triage.pdf").unlink()
            result = validate_manual(manual, SCHEMA)
            self.assertFalse(result["ok"])
            self.assertFalse(_check_names(result)["CH-02: PDF exists"])

    def test_wrong_title_in_manifest_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            manual = Path(tmp) / "manual"
            shutil.copytree(ROOT / "manual", manual)
            manifest_path = manual / "MANIFEST.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["order"][1]["title"] = "Something Else Entirely"
            manifest_path.write_text(json.dumps(manifest, indent=2))
            result = validate_manual(manual, SCHEMA)
            self.assertFalse(result["ok"])
            self.assertFalse(
                _check_names(result)["CH-02: printed title matches manifest"])
            # The other chapters still pass their title checks.
            self.assertTrue(
                _check_names(result)["CH-01: printed title matches manifest"])

    def test_hash_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            manual = Path(tmp) / "manual"
            shutil.copytree(ROOT / "manual", manual)
            # Appending a byte changes the hash; pypdf still reads the file.
            path = manual / "CH-04-roles-communication-documentation.pdf"
            with open(path, "ab") as fh:
                fh.write(b"\n")
            result = validate_manual(manual, SCHEMA)
            self.assertFalse(result["ok"])
            self.assertFalse(
                _check_names(result)["CH-04: manifest hash matches"])

    def test_missing_appendix_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            manual = Path(tmp) / "manual"
            shutil.copytree(ROOT / "manual", manual)
            manifest_path = manual / "MANIFEST.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["order"] = [e for e in manifest["order"]
                                 if e.get("role") != "appendix"]
            manifest_path.write_text(json.dumps(manifest, indent=2))
            result = validate_manual(manual, SCHEMA)
            self.assertFalse(result["ok"])
            self.assertFalse(_check_names(result)["schema appendix listed"])

    def test_bad_schema_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_schema = Path(tmp) / "schema.json"
            bad_schema.write_text("{not valid json", encoding="utf-8")
            result = validate_manual(ROOT / "manual", bad_schema)
            self.assertFalse(result["ok"])
            self.assertFalse(_check_names(result)["schema parses"])

    def test_missing_schema_file_fails(self):
        result = validate_manual(ROOT / "manual", ROOT / "no-such-schema.json")
        self.assertFalse(result["ok"])
        self.assertFalse(_check_names(result)["schema file exists"])

    def test_missing_manifest_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            manual = Path(tmp) / "manual"
            manual.mkdir()
            result = validate_manual(manual, SCHEMA)
            self.assertFalse(result["ok"])
            self.assertFalse(_check_names(result)["manifest loads"])

    def test_missing_manual_dir_fails(self):
        result = validate_manual(ROOT / "no-such-manual", SCHEMA)
        self.assertFalse(result["ok"])


if __name__ == "__main__":
    unittest.main()
