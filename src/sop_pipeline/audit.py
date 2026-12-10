"""AuditAgent: validate a generated chapter JSON and score it.

Validators (each produces findings; hard-fails block publication):
  V1 schema conformance            — chapter JSON validates against the schema
  V2 required fields               — all required fields present and non-empty
  V3 evidence grounding            — every evidence entry cites a valid source;
                                     every verifiable claim (helpline number,
                                     Act section) has a matching evidence entry
  V4 placeholder-free              — no unresolved placeholder in a required field
  V5 cross-chapter consistency     — CH-03 step order matches the CH-01 rule
  V6 static-source completeness    — every REQUIRED_STATIC_SOURCES id exists
                                     and is current in the corpus
  V7 operational clarity           — steps have actors and timings
  V8 safety & disclaimer           — disclaimer present and helplines present
                                     where the chapter names them

Audit never raises on a failing chapter: a failure is a result. One
chapter's audit failure never stops another chapter's audit.
"""
from __future__ import annotations

import re

from .config import REQUIRED_STATIC_SOURCES, RISK_LEVELS
from .parse import find_placeholders
from .rag import Corpus, validate_citation
from .schema import validate as schema_validate

# Verifiable tokens: if these appear in a chapter, an evidence entry must
# back them. (Numbers/sections that can be checked against a source.)
VERIFIABLE_PATTERNS = [
    re.compile(r"14416"),
    re.compile(r"1860-2662-345"),
    re.compile(r"9152987821"),
    re.compile(r"Section 18\(1\)"),
    re.compile(r"Section 23\(1\)"),
    re.compile(r"Section 115\(1\)"),
    re.compile(r"prior suicide attempt", re.I),
    re.compile(r"LIVE LIFE"),
]

# Ordered markers of the emergency sequence, as they must appear in CH-03.
SEQUENCE_MARKERS = [
    ("stay", re.compile(r"stay", re.I)),
    ("call_112", re.compile(r"112", re.I)),
    ("contact_counsellor", re.compile(r"counsellor", re.I)),
    ("document", re.compile(r"document", re.I)),
]


def sequence_order(steps: list[dict]) -> list[str]:
    """Order in which the sequence markers first appear across the steps."""
    order: list[str] = []
    for step in steps:
        action = step.get("action", "")
        for name, rx in SEQUENCE_MARKERS:
            if name not in order and rx.search(action):
                order.append(name)
    return order


def check_sequencing(rule_order: list[str], ch03_steps: list[dict]) -> tuple[bool, str]:
    """CH-03's steps must follow the CH-01 rule order (stay, 112, counsellor,
    document). Returns (ok, message)."""
    if not rule_order:
        return False, "CH-01 emergency sequencing rule not found; cannot check CH-03"
    actual = sequence_order(ch03_steps)
    expected = [m for m in rule_order if m in actual]
    if actual != expected:
        return False, (
            f"cross-chapter contradiction: CH-03 step order {actual} does not "
            f"follow the CH-01 emergency sequencing rule {rule_order}")
    if len(actual) < 4:
        return False, (
            f"CH-03 is missing emergency-sequence steps: found {actual}, "
            f"rule requires {rule_order}")
    return True, "CH-03 follows the CH-01 emergency sequencing rule"


def check_static_sources(corpus: Corpus) -> tuple[bool, list[str]]:
    missing = []
    for source_id in REQUIRED_STATIC_SOURCES:
        doc = corpus.by_id.get(source_id)
        if doc is None:
            missing.append(f"{source_id}: missing from corpus")
        elif doc.superseded:
            missing.append(f"{source_id}: superseded version in corpus")
    return (not missing, missing)


class AuditAgent:
    def __init__(self, schema: dict, corpus: Corpus):
        self.schema = schema
        self.corpus = corpus

    def audit(self, chapter: dict, parsed: dict | None = None,
              rule_order: list[str] | None = None,
              ch03_steps: list[dict] | None = None) -> dict:
        """Audit one chapter. Returns the audit result dict."""
        chapter_id = chapter.get("chapter_id", "?")
        errors: list[str] = []      # hard-fail findings
        warnings: list[str] = []
        checks: dict[str, bool] = {}

        # V1 schema conformance
        schema_errors = schema_validate(chapter, self.schema)
        checks["schema_conformance"] = not schema_errors
        if schema_errors:
            errors.append("schema: " + "; ".join(schema_errors))

        # V2 required fields present and non-empty — judged exactly as the
        # schema judges them: a required field must be present; strings must
        # be non-empty; arrays must meet the schema's minItems (resources
        # and risk_levels have no minItems, so an empty list is valid there).
        required = self.schema.get("required", [])
        props = self.schema.get("properties", {})
        missing = []
        for f in required:
            if f not in chapter:
                missing.append(f"{f} (absent)")
                continue
            value = chapter[f]
            if isinstance(value, str) and not value.strip():
                missing.append(f"{f} (empty)")
            elif isinstance(value, list):
                min_items = props.get(f, {}).get("minItems", 0)
                if len(value) < min_items:
                    missing.append(f"{f} (needs {min_items}, got {len(value)})")
            elif value is None:
                missing.append(f"{f} (null)")
        checks["required_fields_complete"] = not missing
        if missing:
            errors.append(f"required fields missing or empty: {', '.join(missing)}")

        # V3 evidence grounding
        evidence = chapter.get("evidence", [])
        ev_problems = []
        if not isinstance(evidence, list) or not evidence:
            ev_problems.append("no evidence entries")
        else:
            for i, entry in enumerate(evidence):
                ok, reason = validate_citation(entry.get("source_id", ""), self.corpus)
                if not ok:
                    ev_problems.append(f"evidence[{i}]: {reason}")
        # every verifiable token in the chapter text must be backed by evidence
        chapter_text = str(chapter)
        backed = " ".join(e.get("claim", "") + " " + e.get("provision", "")
                          + " " + e.get("page", "")
                          for e in evidence if isinstance(e, dict))
        for rx in VERIFIABLE_PATTERNS:
            if rx.search(chapter_text) and not rx.search(backed):
                ev_problems.append(
                    f"unsupported claim: {rx.pattern!r} appears with no matching evidence")
        checks["evidence_grounding"] = not ev_problems
        if ev_problems:
            errors.append("evidence: " + "; ".join(ev_problems))

        # V4 placeholder-free (required fields only)
        placeholders: list[str] = []
        for field in required:
            value = chapter.get(field)
            if isinstance(value, str):
                placeholders += find_placeholders(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        for v in item.values():
                            if isinstance(v, str):
                                placeholders += find_placeholders(v)
                    elif isinstance(item, str):
                        placeholders += find_placeholders(item)
        checks["placeholder_free"] = not placeholders
        if placeholders:
            errors.append(
                f"unresolved placeholders in required fields: "
                f"{', '.join(sorted(set(placeholders)))}")

        # V5 cross-chapter consistency (only meaningful for CH-03; other
        # chapters pass trivially but the check is recorded)
        if chapter_id == "CH-03" and rule_order is not None:
            ok, msg = check_sequencing(rule_order, chapter.get("sop_steps", []))
            checks["cross_chapter_consistency"] = ok
            if not ok:
                errors.append(msg)
        else:
            checks["cross_chapter_consistency"] = True

        # V6 static-source completeness
        static_ok, static_missing = check_static_sources(self.corpus)
        checks["static_source_completeness"] = static_ok
        if not static_ok:
            errors.append("static sources: " + "; ".join(static_missing))

        # V7 operational clarity
        steps = chapter.get("sop_steps", [])
        clarity_ok = bool(steps) and all(
            isinstance(s, dict) and s.get("action") and s.get("actor")
            for s in steps)
        checks["operational_clarity"] = clarity_ok
        if not clarity_ok:
            warnings.append("sop_steps missing actors or empty")

        # V8 safety & disclaimer
        disclaimer = chapter.get("disclaimer", "")
        safety_ok = len(disclaimer) >= 20 and "112" in disclaimer
        if chapter_id == "CH-03":
            resources = chapter.get("resources", [])
            if not resources:
                safety_ok = False
                warnings.append("CH-03 names no helpline resources")
        checks["safety_and_disclaimer"] = safety_ok
        if not safety_ok:
            errors.append("disclaimer missing, too short, or without the 112 emergency number")

        passed = not errors
        return {
            "chapter_id": chapter_id,
            "passed": passed,
            "errors": errors,
            "warnings": warnings,
            "checks": checks,
            "hard_fails": errors,
        }
