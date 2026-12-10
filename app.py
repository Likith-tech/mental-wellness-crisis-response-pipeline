"""Web UI for the SOP pipeline (Flask).

Wraps the SAME pipeline code as the CLI — no duplicated logic. Pages:
  /                  dashboard: run generate/audit, pick a chapter, view JSON
  /api/status        manual chapters + current outputs + publication status
  /api/run           POST {mode, chapter, resume, force, provider} -> run report
  /api/chapter/<id>  chapter JSON
  /api/evidence/<id> live RAG evidence for one chapter (scores, provenance)
  /api/publication   publication gate result

Paths come from SOP_* env vars so tests and deploys can point the app at
any manual/output folders. Defaults are the project-root folders.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from flask import Flask, jsonify, render_template, request

from sop_pipeline.generate import GenerateAgent
from sop_pipeline.ingest import ingest_chapter, list_chapters
from sop_pipeline.parse import parse_chapter
from sop_pipeline.pipeline import Pipeline
from sop_pipeline.providers import get_provider
from sop_pipeline.rag import Corpus

ROOT = Path(__file__).resolve().parent

MANUAL_DIR = os.environ.get("SOP_MANUAL_DIR", str(ROOT / "manual"))
OUT_DIR = os.environ.get("SOP_OUT_DIR", str(ROOT / "out"))
CHECKPOINT_DIR = os.environ.get("SOP_CHECKPOINT_DIR", str(ROOT / "checkpoints"))
CORPUS_DIR = os.environ.get("SOP_CORPUS_DIR", str(ROOT / "rag_corpus"))
SCHEMA_PATH = os.environ.get("SOP_SCHEMA_PATH",
                             str(ROOT / "schema" / "sop_chapter.schema.json"))

app = Flask(__name__, template_folder=str(ROOT / "templates"))


def make_pipeline(provider: str = "mock") -> Pipeline:
    return Pipeline(
        manual_dir=MANUAL_DIR, out_dir=OUT_DIR, checkpoint_dir=CHECKPOINT_DIR,
        corpus_dir=CORPUS_DIR, schema_path=SCHEMA_PATH, provider_name=provider)


def _read_json(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/status")
def status():
    out = Path(OUT_DIR)
    chapters = []
    for entry in list_chapters(MANUAL_DIR):
        cid = entry["chapter_id"]
        chapter_json = _read_json(out / f"{cid}.json")
        audit_json = _read_json(out / f"{cid}.audit.json")
        chapters.append({
            "chapter_id": cid,
            "title": entry["title"],
            "file": entry["file"],
            "generated": chapter_json is not None,
            "audit": audit_json["audit"] if audit_json else None,
            "score": audit_json["score"] if audit_json else None,
        })
    publication = _read_json(out / "publication.json")
    return jsonify({"chapters": chapters, "publication": publication})


@app.post("/api/run")
def run():
    body = request.get_json(silent=True) or {}
    mode = body.get("mode", "both")
    if mode not in ("generate", "audit", "both"):
        return jsonify({"error": f"bad mode {mode!r}"}), 400
    chapter = body.get("chapter") or None
    provider = body.get("provider", "mock")
    try:
        pipeline = make_pipeline(provider)
        report = pipeline.run(mode=mode, chapter_filter=chapter,
                              resume=bool(body.get("resume")),
                              force=bool(body.get("force")))
    except Exception as exc:  # bad input / provider config -> 400, not a crash
        return jsonify({"error": str(exc)}), 400
    summary = {
        "run_id": report["run_id"],
        "mode": report["mode"],
        "provider": report["provider"],
        "exit_code": report["exit_code"],
        "publication": report["publication"],
        "chapters": {cid: {"state": c.get("state"),
                           "score": c.get("score", {}).get("aggregate")
                           if isinstance(c.get("score"), dict) else None,
                           "error": c.get("error")}
                     for cid, c in report["chapters"].items()},
    }
    return jsonify(summary)


@app.get("/api/chapter/<chapter_id>")
def chapter(chapter_id: str):
    data = _read_json(Path(OUT_DIR) / f"{chapter_id}.json")
    if data is None:
        return jsonify({"error": f"no generated JSON for {chapter_id}"}), 404
    audit = _read_json(Path(OUT_DIR) / f"{chapter_id}.audit.json")
    return jsonify({"chapter": data, "audit": audit["audit"] if audit else None,
                    "score": audit["score"] if audit else None})


@app.get("/api/evidence/<chapter_id>")
def evidence(chapter_id: str):
    entries = {e["chapter_id"]: e for e in list_chapters(MANUAL_DIR)}
    if chapter_id not in entries:
        return jsonify({"error": f"unknown chapter {chapter_id}"}), 404
    corpus = Corpus.load(CORPUS_DIR)
    parsed = parse_chapter(ingest_chapter(MANUAL_DIR, entries[chapter_id]))
    agent = GenerateAgent(corpus, get_provider("mock"), run_id="web")
    retrieval = agent.retrieve_evidence(parsed)
    return jsonify({
        "chapter_id": chapter_id,
        "query": retrieval["query"],
        "abstained": retrieval["abstained"],
        "retrieved_count": retrieval["retrieved_count"],
        "quarantined": retrieval["quarantined"],
        "evidence": retrieval["evidence"],
    })


@app.get("/api/publication")
def publication():
    data = _read_json(Path(OUT_DIR) / "publication.json")
    if data is None:
        return jsonify({"error": "no publication result yet; run the pipeline first"}), 404
    return jsonify(data)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)
