"""Add curated `keywords` front-matter to every corpus document.

Keywords are the explicit relevance contract: a document is evidence for
a chapter only when one of its keywords appears in the chapter text.
Run once; idempotent (skips files that already have a keywords line).
"""
from __future__ import annotations

import sys
from pathlib import Path

KEYWORDS = {
    "mhca-2017-s18.md": "section 18(1), access mental healthcare, affordable cost",
    "mhca-2017-s23.md": "section 23(1), right to confidentiality, confidentiality in respect",
    "mhca-2017-s115.md": "section 115(1), severe stress, attempt to commit suicide",
    "mhca-1987-repealed.md": "mental health act 1987, repealed",
    "who-suicide-2026.md": "prior suicide attempt, suicide attempt, live life, mhgap, 740,000",
    "us-campus-guidance.md": "988, suicide and crisis lifeline",
    "erss-112.md": "112, one india one emergency number, erss",
    "telemanas-14416.md": "14416, tele manas, 1-800-891-4416",
    "vandrevala-18602662345.md": "1860-2662-345, vandrevala, 1800-233-3330",
    "icall-9152987821.md": "9152987821, icall, tiss",
    "campus-responder-roster.md": "on-call counsellor, roster",
    "template-t01-incident-log.md": "incident log, template t-01",
    "template-t02-review.md": "incident review, template t-02",
}


def main() -> int:
    root = Path(__file__).resolve().parent.parent / "rag_corpus"
    changed = 0
    for path in sorted(root.rglob("*.md")):
        if path.name not in KEYWORDS:
            print(f"WARN no keywords defined for {path.name}")
            continue
        text = path.read_text(encoding="utf-8")
        if "keywords:" in text:
            continue
        line = f"keywords: '{KEYWORDS[path.name]}'\n"
        # Insert after the claim: line (claim is always present).
        marker = "claim:"
        idx = text.find(marker)
        if idx == -1:
            print(f"WARN no claim line in {path.name}")
            continue
        end = text.find("\n", idx)
        text = text[: end + 1] + line + text[end + 1:]
        path.write_text(text, encoding="utf-8")
        changed += 1
        print(f"added keywords to {path.name}")
    print(f"changed {changed} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
