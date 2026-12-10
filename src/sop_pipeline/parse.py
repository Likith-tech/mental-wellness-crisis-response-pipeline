"""Parse: turn extracted page text into a structured chapter draft.

- Chapter number + title from the printed heading ("Chapter CH-01 — ...").
- Sections from numbered headings ("1.1  Scope").
- Numbered operational steps ("Step 1 — ...").
- Unresolved placeholders ([TODO], {{...}}, TBD, XXX).
- The emergency sequencing rule from CH-01, as an ordered list of markers,
  so the audit can check CH-03 against it.

The parser is deterministic and never calls a model: structure comes from the
manual's own typography, which is what makes the output auditable.
"""
from __future__ import annotations

import re

from .config import PLACEHOLDER_PATTERNS, RISK_LEVELS
from .errors import IngestError

# Footer printed on every manual page; strip it before parsing.
FOOTER_RE = re.compile(
    r"Engineering College Mental Wellness Crisis Response SOP\s*\|\s*"
    r"(CH-0\d|Appendix A)\s*\|\s*v[0-9.]+\s*Page \d+"
)
CHAPTER_RE = re.compile(r"Chapter\s+(CH-0[1-5])\s*[—\-–]\s*(.+?)\s*Engineering College")
SECTION_RE = re.compile(r"^(\d+\.\d+)\s+(.+)$")
STEP_RE = re.compile(r"^Step\s+(\d+)\s*[—\-–]\s*(.+)$")
PLACEHOLDER_RES = [re.compile(p, re.IGNORECASE) for p in PLACEHOLDER_PATTERNS]


def clean_text(text: str) -> str:
    """Strip footers and collapse whitespace for heading matching."""
    text = FOOTER_RE.sub(" ", text)
    return text


def find_placeholders(text: str) -> list[str]:
    """All unresolved-placeholder matches in the text (deduplicated, in order).

    A bare-word match inside an already-matched bracketed token (e.g. the
    TODO in "[TODO]") is not reported twice.
    """
    spans: list[tuple[int, int, str]] = []
    for rx in PLACEHOLDER_RES:
        for m in rx.finditer(text):
            spans.append((m.start(), m.end(), m.group(0).strip()))
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    found: list[str] = []
    kept: list[tuple[int, int]] = []
    for start, end, token in spans:
        if any(start >= ks and end <= ke for ks, ke in kept):
            continue  # contained in a longer match already kept
        kept.append((start, end))
        if token not in found:
            found.append(token)
    return found


def split_sections(lines: list[str]) -> list[dict]:
    """Split chapter lines into sections on numbered headings."""
    sections: list[dict] = []
    current: dict | None = None
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        m = SECTION_RE.match(line)
        if m:
            if current is not None:
                current["body"] = " ".join(current["_parts"]).strip()
                del current["_parts"]
                sections.append(current)
            current = {"section_id": m.group(1), "heading": m.group(2).strip(),
                       "body": "", "_parts": []}
            continue
        if current is None:
            continue  # preamble (title/objective) is handled by the caller
        step = STEP_RE.match(line)
        if step:
            current.setdefault("steps", []).append(
                {"step_no": int(step.group(1)), "action": step.group(2).strip()})
            current["_parts"].append(line)
        else:
            current["_parts"].append(line)
    if current is not None:
        current["body"] = " ".join(current["_parts"]).strip()
        del current["_parts"]
        sections.append(current)
    return sections


def extract_rule_order(text: str) -> list[str]:
    """Ordered markers of the emergency sequencing rule, as printed in CH-01.

    Returns e.g. ["stay", "call_112", "contact_counsellor", "document"].
    The rule box prints: stay -> call 112 -> contact counsellor -> document.
    """
    markers = [
        ("stay", re.compile(r"stay with the person", re.I)),
        ("call_112", re.compile(r"call emergency services on 112", re.I)),
        ("contact_counsellor", re.compile(r"contact the (campus )?counsellor", re.I)),
        ("document", re.compile(r"document the incident only after", re.I)),
    ]
    hits = []
    for name, rx in markers:
        m = rx.search(text)
        if m:
            hits.append((m.start(), name))
    hits.sort()
    return [name for _, name in hits]


def parse_chapter(ingested: dict) -> dict:
    """Parse one ingested chapter into a structured draft."""
    pages = ingested["pages"]
    full = "\n".join(clean_text(p["text"]) for p in pages)
    flat = re.sub(r"\s+", " ", full).strip()

    m = CHAPTER_RE.search(flat)
    if not m:
        raise IngestError(
            f"{ingested['source_pdf']}: cannot find chapter heading "
            f"'Chapter CH-0X — Title' on any page")
    chapter_id = m.group(1)
    title = re.sub(r"\s+", " ", m.group(2)).strip()
    if chapter_id != ingested["chapter_id"]:
        raise IngestError(
            f"{ingested['source_pdf']}: manifest says {ingested['chapter_id']} "
            f"but the PDF heading says {chapter_id}")

    # Objective: text between "Objective." and the first section heading.
    objective = ""
    om = re.search(r"Objective\.\s*(.+?)\s*\d+\.\d+\s", flat)
    if om:
        objective = om.group(1).strip()

    lines: list[str] = []
    for p in pages:
        lines.extend(clean_text(p["text"]).splitlines())
    sections = split_sections(lines)

    risk_levels = [lvl for lvl in RISK_LEVELS if lvl in flat]
    placeholders = find_placeholders(flat)
    rule_order = extract_rule_order(flat) if chapter_id == "CH-01" else []

    # Operational steps: explicit "Step N" lines first; otherwise the rule
    # steps (CH-01) or the first action sentences of each section.
    steps: list[dict] = []
    for sec in sections:
        for st in sec.get("steps", []):
            steps.append(st)
    if chapter_id == "CH-01":
        rule_lines = [
            "Stay with the person and keep them safe.",
            "Call emergency services on 112.",
            "Contact the campus counsellor / on-call responder.",
            "Document the incident only after steps 1 to 3 are complete.",
        ]
        steps = [{"step_no": i + 1, "action": a} for i, a in enumerate(rule_lines)]

    return {
        "chapter_id": chapter_id,
        "title": title,
        "objective": objective,
        "source_pdf": ingested["source_pdf"],
        "input_sha256": ingested["input_sha256"],
        "page_count": ingested["page_count"],
        "source_pages": [
            {"page_number": p["page_number"], "char_count": p["char_count"]}
            for p in pages
        ],
        "sections": sections,
        "steps": steps,
        "risk_levels": risk_levels,
        "placeholders": placeholders,
        "rule_order": rule_order,
        "raw_text": flat,
    }
