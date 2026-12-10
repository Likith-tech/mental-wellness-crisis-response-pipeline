"""Ingest: read the manual folder in its fixed order and extract PDF text
one page at a time, preserving page order and page boundaries.

The manifest (manual/MANIFEST.json) is the source of truth for chapter order.
Only entries with role "chapter" are ingested as chapters; the appendix is
ingested separately for the schema cross-check, never as a chapter.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pypdf import PdfReader

from .errors import BadInputError, IngestError


def sha256_file(path: str | Path) -> str:
    """SHA-256 hex digest of a file's bytes."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(manual_dir: str | Path) -> dict:
    """Load and validate manual/MANIFEST.json."""
    manual_dir = Path(manual_dir)
    manifest_path = manual_dir / "MANIFEST.json"
    if not manual_dir.is_dir():
        raise BadInputError(f"manual directory not found: {manual_dir}")
    if not manifest_path.is_file():
        raise BadInputError(f"MANIFEST.json not found in {manual_dir}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BadInputError(f"MANIFEST.json is not valid JSON: {exc}") from exc
    entries = manifest.get("order")
    if not isinstance(entries, list) or not entries:
        raise BadInputError("MANIFEST.json has no chapter order")
    chapters = [e for e in entries if e.get("role") == "chapter"]
    if not chapters:
        raise BadInputError("MANIFEST.json lists no chapters")
    return manifest


def list_chapters(manual_dir: str | Path) -> list[dict]:
    """Chapter entries from the manifest, in fixed order."""
    manifest = load_manifest(manual_dir)
    return [e for e in manifest["order"] if e.get("role") == "chapter"]


def extract_pages(pdf_path: str | Path) -> list[dict]:
    """Extract text page by page. Returns one dict per page, in order.

    Each dict: {"page_number": int (1-based), "text": str, "char_count": int}.
    Raises IngestError if the file is missing, encrypted, or has no text.
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.is_file():
        raise IngestError(f"PDF not found: {pdf_path}")
    try:
        reader = PdfReader(str(pdf_path))
    except Exception as exc:  # corrupt / unreadable PDF
        raise IngestError(f"cannot open PDF {pdf_path}: {exc}") from exc
    if reader.is_encrypted:
        raise IngestError(f"PDF is encrypted and cannot be read: {pdf_path}")
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            raise IngestError(f"cannot extract page {i} of {pdf_path}: {exc}") from exc
        pages.append({"page_number": i, "text": text, "char_count": len(text)})
    if not pages:
        raise IngestError(f"PDF has no pages: {pdf_path}")
    if all(p["char_count"] == 0 for p in pages):
        raise IngestError(f"PDF has no extractable text (scanned image?): {pdf_path}")
    return pages


def ingest_chapter(manual_dir: str | Path, entry: dict) -> dict:
    """Ingest one chapter PDF: pages + file hash + manifest metadata."""
    pdf_path = Path(manual_dir) / entry["file"]
    pages = extract_pages(pdf_path)
    return {
        "chapter_id": entry["chapter_id"],
        "title_manifest": entry["title"],
        "source_pdf": entry["file"],
        "input_sha256": sha256_file(pdf_path),
        "pages": pages,
        "page_count": len(pages),
    }
