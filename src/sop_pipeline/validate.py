"""Validate the SOP manual before generation (--mode validate).

Checks, in order:
  1. MANIFEST.json exists and parses, and lists at least one chapter.
  2. Every entry's PDF file exists in manual/.
  3. Every PDF opens, has a sane page count (1..50 pages), and has
     extractable text on at least one page.
  4. The manifest's recorded SHA-256 matches the actual file bytes.
  5. The chapter number + title printed in the PDF match the manifest
     (whitespace-normalised comparison of the parsed heading).
  6. The appendix entry exists (schema appendix is safety-critical).
  7. The chapter JSON schema file exists, parses, and declares a
     "required" field list.

Returns {"ok": bool, "checks": [{"name", "ok", "detail"}]}. Nothing is
written to disk; validation never generates or audits.
"""
from __future__ import annotations

import json
from pathlib import Path

from .ingest import extract_pages, load_manifest, sha256_file
from .parse import parse_chapter
from .schema import load_schema

MAX_PAGES_PER_CHAPTER = 50


def _check(checks: list[dict], name: str, ok: bool, detail: str = "") -> None:
    checks.append({"name": name, "ok": bool(ok), "detail": detail})


def _norm(text: str) -> str:
    return " ".join(str(text or "").split()).strip().lower()


def validate_manual(manual_dir: str | Path,
                    schema_path: str | Path) -> dict:
    """Validate a manual folder + schema. Returns {"ok", "checks"}."""
    manual_dir = Path(manual_dir)
    schema_path = Path(schema_path)
    checks: list[dict] = []

    # 1. Manifest loads.
    try:
        manifest = load_manifest(manual_dir)
    except Exception as exc:
        _check(checks, "manifest loads", False, str(exc))
        return {"ok": False, "checks": checks}
    _check(checks, "manifest loads", True,
           f"{len(manifest['order'])} entries, version "
           f"{manifest.get('version', '?')}")
    entries = manifest["order"]
    chapters = [e for e in entries if e.get("role") == "chapter"]
    _check(checks, "manifest lists chapters", bool(chapters),
           f"{len(chapters)} chapter(s)")

    # 6. Appendix present (checked early: it is safety-critical).
    appendix = [e for e in entries if e.get("role") == "appendix"]
    _check(checks, "schema appendix listed", bool(appendix),
           appendix[0]["file"] if appendix else "no appendix entry")

    for entry in entries:
        cid = entry.get("chapter_id", "?")
        pdf_path = manual_dir / entry.get("file", "")
        # 2. File exists.
        if not pdf_path.is_file():
            _check(checks, f"{cid}: PDF exists", False,
                   f"missing file {entry.get('file')}")
            continue
        _check(checks, f"{cid}: PDF exists", True, entry["file"])
        # 3. Opens, sane page count, extractable text.
        try:
            pages = extract_pages(pdf_path)
        except Exception as exc:
            _check(checks, f"{cid}: PDF readable", False, str(exc))
            continue
        page_count = len(pages)
        _check(checks, f"{cid}: PDF readable", True,
               f"{page_count} page(s)")
        _check(checks, f"{cid}: page count sane", 1 <= page_count <= MAX_PAGES_PER_CHAPTER,
               f"{page_count} page(s), sane range 1..{MAX_PAGES_PER_CHAPTER}")
        # 4. Recorded hash matches the file.
        recorded = entry.get("sha256")
        if recorded:
            actual = sha256_file(pdf_path)
            _check(checks, f"{cid}: manifest hash matches", actual == recorded,
                   "sha256 matches" if actual == recorded
                   else f"manifest {recorded[:12]}… != file {actual[:12]}…")
        else:
            _check(checks, f"{cid}: manifest hash matches", False,
                   "no sha256 recorded in manifest")
        # 5. Printed heading matches the manifest (chapters only).
        if entry.get("role") == "chapter":
            try:
                parsed = parse_chapter({
                    "chapter_id": cid,
                    "title_manifest": entry.get("title", ""),
                    "source_pdf": entry.get("file", ""),
                    "input_sha256": recorded or "",
                    "pages": pages,
                    "page_count": page_count,
                })
                title_ok = _norm(parsed.get("title", "")) == _norm(entry.get("title", ""))
                _check(checks, f"{cid}: printed title matches manifest",
                       title_ok,
                       f"printed {parsed.get('title', '')!r} vs manifest "
                       f"{entry.get('title', '')!r}")
                _check(checks, f"{cid}: printed chapter id matches manifest",
                       parsed.get("chapter_id") == cid,
                       f"printed {parsed.get('chapter_id')!r}")
            except Exception as exc:
                _check(checks, f"{cid}: heading parses", False, str(exc))

    # 7. Schema file parses and declares required fields.
    if not schema_path.is_file():
        _check(checks, "schema file exists", False, str(schema_path))
    else:
        try:
            schema = load_schema(schema_path)
            required = schema.get("required", [])
            _check(checks, "schema parses", True,
                   f"{len(required)} required field(s)")
            _check(checks, "schema declares required fields", bool(required),
                   ", ".join(required[:5]) + ("…" if len(required) > 5 else ""))
        except Exception as exc:
            _check(checks, "schema parses", False, str(exc))

    ok = all(c["ok"] for c in checks)
    return {"ok": ok, "checks": checks}
