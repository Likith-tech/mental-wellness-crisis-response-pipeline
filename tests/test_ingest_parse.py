"""Tests: ingest (page-by-page, order, boundaries) and parse."""
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sop_pipeline.ingest import extract_pages, ingest_chapter, list_chapters
from sop_pipeline.parse import find_placeholders, parse_chapter

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "manual"


class TestIngest(unittest.TestCase):
    def test_manifest_order(self):
        chapters = list_chapters(MANUAL)
        self.assertEqual([c["chapter_id"] for c in chapters],
                         ["CH-01", "CH-02", "CH-03", "CH-04", "CH-05"])

    def test_pages_in_order_with_boundaries(self):
        pages = extract_pages(MANUAL / "CH-01-scope-definitions-emergency-sequencing.pdf")
        self.assertEqual([p["page_number"] for p in pages], [1, 2])
        # Page 1 holds the title; page 2 holds the legal basis — boundaries kept.
        self.assertIn("Chapter CH-01", pages[0]["text"])
        self.assertIn("Legal basis", pages[1]["text"])
        for p in pages:
            self.assertGreater(p["char_count"], 0)

    def test_ingest_hash(self):
        entry = list_chapters(MANUAL)[0]
        ingested = ingest_chapter(MANUAL, entry)
        self.assertEqual(len(ingested["input_sha256"]), 64)
        self.assertEqual(ingested["page_count"], 2)

    def test_missing_pdf_raises(self):
        from sop_pipeline.errors import IngestError
        with self.assertRaises(IngestError):
            extract_pages(MANUAL / "CH-99-nope.pdf")


class TestParse(unittest.TestCase):
    def setUp(self):
        self.parsed = {}
        for entry in list_chapters(MANUAL):
            self.parsed[entry["chapter_id"]] = parse_chapter(
                ingest_chapter(MANUAL, entry))

    def test_chapter_titles(self):
        expected = {
            "CH-01": "Scope, Definitions and Emergency Sequencing Rule",
            "CH-02": "Identification and Triage",
            "CH-03": "Immediate Response and Escalation",
            "CH-04": "Roles, Communication and Documentation",
            "CH-05": "Aftercare, Review and Improvement",
        }
        for cid, title in expected.items():
            self.assertEqual(self.parsed[cid]["title"], title)
            self.assertEqual(self.parsed[cid]["chapter_id"], cid)

    def test_sections_present(self):
        self.assertGreaterEqual(len(self.parsed["CH-01"]["sections"]), 4)
        self.assertEqual(self.parsed["CH-01"]["sections"][0]["section_id"], "1.1")
        self.assertTrue(self.parsed["CH-01"]["objective"].startswith("Define what"))

    def test_rule_order_ch01(self):
        self.assertEqual(self.parsed["CH-01"]["rule_order"],
                         ["stay", "call_112", "contact_counsellor", "document"])

    def test_ch03_steps_follow_rule(self):
        steps = self.parsed["CH-03"]["steps"]
        self.assertEqual(len(steps), 4)
        actions = " | ".join(s["action"] for s in steps)
        self.assertLess(actions.index("Stay with the person"),
                        actions.index("Call emergency services on 112"))
        self.assertLess(actions.index("Call emergency services on 112"),
                        actions.index("on-call counsellor"))
        self.assertLess(actions.index("on-call counsellor"),
                        actions.index("Document the incident"))

    def test_placeholders_detected(self):
        self.assertEqual(find_placeholders("Fill [TODO] this and {{name}}"),
                         ["[TODO]", "{{name}}"])
        self.assertEqual(find_placeholders("No placeholders here."), [])
        for parsed in self.parsed.values():
            self.assertEqual(parsed["placeholders"], [])

    def test_risk_levels(self):
        self.assertEqual(self.parsed["CH-02"]["risk_levels"],
                         ["LOW", "MODERATE", "HIGH", "CRISIS"])


if __name__ == "__main__":
    unittest.main()
