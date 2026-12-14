"""Web UI for the SOP pipeline (Flask).

Wraps the SAME pipeline code as the CLI — no duplicated logic. Pages:
  /                  dashboard: run generate/audit, pick a chapter, view JSON
  /api/status        manual chapters + current outputs + publication status
  /api/run           POST {mode, chapter, resume, force, provider} -> run report
  /api/chapter/<id>  chapter JSON
  /api/evidence/<id> live RAG evidence for one chapter (scores, provenance)
  /api/publication   publication gate result
  /api/runs          run-history records (newest first)
  /api/runs/<id>     one run record
  /api/metrics       Section 3D metrics over the run records
  /api/compare       GET ?run_a=<id>&run_b=<id> -> per-chapter score deltas
  /api/faults        the 13 fault-injection scenarios
  /api/fault         POST {fault_id} -> run one fault scenario live
  /api/download/chapter/<id>  chapter JSON as a file download
  /api/download/report         run_report.json as a file download

Paths come from SOP_* env vars so tests and deploys can point the app at
any manual/output folders. Defaults are the project-root folders.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from flask import Flask, jsonify, render_template, request, send_file

from sop_pipeline.faults import FAULTS, run_fault
from sop_pipeline.generate import GenerateAgent
from sop_pipeline.ingest import ingest_chapter, list_chapters
from sop_pipeline.metrics import compare_runs, summarize
from sop_pipeline.parse import parse_chapter
from sop_pipeline.pipeline import Pipeline
from sop_pipeline.providers import get_provider
from sop_pipeline.rag import Corpus
from sop_pipeline.runlog import load_run_record, load_run_records

ROOT = Path(__file__).resolve().parent

MANUAL_DIR = os.environ.get("SOP_MANUAL_DIR", str(ROOT / "manual"))
OUT_DIR = os.environ.get("SOP_OUT_DIR", str(ROOT / "out"))
CHECKPOINT_DIR = os.environ.get("SOP_CHECKPOINT_DIR", str(ROOT / "checkpoints"))
CORPUS_DIR = os.environ.get("SOP_CORPUS_DIR", str(ROOT / "rag_corpus"))
SCHEMA_PATH = os.environ.get("SOP_SCHEMA_PATH",
                             str(ROOT / "schema" / "sop_chapter.schema.json"))
RUNS_DIR = os.environ.get("SOP_RUNS_DIR", str(ROOT / "runs"))

app = Flask(__name__, template_folder=str(ROOT / "templates"))


def make_pipeline(provider: str = "mock") -> Pipeline:
    return Pipeline(
        manual_dir=MANUAL_DIR, out_dir=OUT_DIR, checkpoint_dir=CHECKPOINT_DIR,
        corpus_dir=CORPUS_DIR, schema_path=SCHEMA_PATH, provider_name=provider,
        runs_dir=RUNS_DIR)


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
    # Enrich each evidence entry with title + date from the corpus so the
    # UI can show full provenance (source, provision, URL, date).
    enriched = []
    for entry in retrieval["evidence"]:
        doc = corpus.by_id.get(entry["source_id"])
        enriched.append({**entry,
                         "title": doc.title if doc else entry["source_id"],
                         "date": doc.date if doc else ""})
    return jsonify({
        "chapter_id": chapter_id,
        "query": retrieval["query"],
        "abstained": retrieval["abstained"],
        "retrieved_count": retrieval["retrieved_count"],
        "quarantined": retrieval["quarantined"],
        "evidence": enriched,
    })


@app.get("/api/publication")
def publication():
    data = _read_json(Path(OUT_DIR) / "publication.json")
    if data is None:
        return jsonify({"error": "no publication result yet; run the pipeline first"}), 404
    return jsonify(data)


@app.get("/api/runs")
def runs():
    records = load_run_records(RUNS_DIR)
    return jsonify({"runs": list(reversed(records)),
                    "count": len(records)})


@app.get("/api/runs/<run_id>")
def one_run(run_id: str):
    record = load_run_record(RUNS_DIR, run_id)
    if record is None:
        return jsonify({"error": f"no run record {run_id!r}"}), 404
    return jsonify(record)


@app.get("/api/metrics")
def metrics():
    records = load_run_records(RUNS_DIR)
    return jsonify(summarize(records))


@app.get("/api/compare")
def compare():
    run_a = request.args.get("run_a", "")
    run_b = request.args.get("run_b", "")
    if not run_a or not run_b:
        return jsonify({"error": "need ?run_a=<id>&run_b=<id>"}), 400
    rec_a = load_run_record(RUNS_DIR, run_a)
    rec_b = load_run_record(RUNS_DIR, run_b)
    if rec_a is None:
        return jsonify({"error": f"no run record {run_a!r}"}), 404
    if rec_b is None:
        return jsonify({"error": f"no run record {run_b!r}"}), 404
    return jsonify(compare_runs(rec_a, rec_b))


@app.get("/api/faults")
def faults():
    return jsonify({"faults": FAULTS})


@app.post("/api/fault")
def fault():
    body = request.get_json(silent=True) or {}
    fault_id = str(body.get("fault_id", ""))
    result = run_fault(fault_id, ROOT)
    status = 200 if fault_id in {f["id"] for f in FAULTS} else 400
    return jsonify(result), status


@app.get("/api/download/chapter/<chapter_id>")
def download_chapter(chapter_id: str):
    path = Path(OUT_DIR) / f"{chapter_id}.json"
    if not path.is_file():
        return jsonify({"error": f"no generated JSON for {chapter_id}"}), 404
    return send_file(path, as_attachment=True,
                     download_name=f"{chapter_id}.json",
                     mimetype="application/json")


@app.get("/api/download/report")
def download_report():
    path = Path(OUT_DIR) / "run_report.json"
    if not path.is_file():
        return jsonify({"error": "no run report yet; run the pipeline first"}), 404
    return send_file(path, as_attachment=True,
                     download_name="run_report.json",
                     mimetype="application/json")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)
