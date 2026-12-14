"""Orchestrator: run generate and/or audit over the manual's chapters.

Fault isolation is the core promise: each chapter is processed inside its
own try/except. A chapter that fails generation, audit, or the provider
never stops the chapters after it. The run report records every chapter's
state, so the run-state table in the assessment (CH-01 pass, CH-02 fail,
CH-03 contradiction, CH-04 timeout, CH-05 static fail) is exactly what
this pipeline can produce and continue from.
"""
from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

from . import __version__
from .audit import AuditAgent, check_static_sources
from .checkpoint import CheckpointStore, hash_json
from .config import (
    EXIT_AUDIT_FAIL,
    EXIT_OK,
    EXIT_PROVIDER_ERROR,
    MANUAL_VERSION,
    PROMPT_VERSION,
)
from .errors import GenerationError, IngestError, ProviderError
from .generate import GenerateAgent
from .ingest import ingest_chapter, list_chapters
from .parse import parse_chapter
from .providers import get_provider
from .rag import Corpus
from .runlog import build_run_record, now_iso, save_run_record
from .schema import load_schema
from .scoring import publication_gate, score_chapter


class Pipeline:
    def __init__(self, manual_dir: str | Path, out_dir: str | Path,
                 checkpoint_dir: str | Path, corpus_dir: str | Path,
                 schema_path: str | Path, provider_name: str = "mock",
                 provider_fault: str | None = None, top_k: int = 5,
                 runs_dir: str | Path | None = None):
        self.manual_dir = Path(manual_dir)
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.checkpoints = CheckpointStore(checkpoint_dir)
        self.corpus = Corpus.load(corpus_dir)
        self.schema = load_schema(schema_path)
        self.provider = get_provider(provider_name, fault=provider_fault)
        self.top_k = top_k
        # Run history lives next to the outputs by default (runs/ beside
        # out/); tests point out_dir at a temp folder, so their records
        # land in the temp folder too and never pollute the repo.
        self.runs_dir = (Path(runs_dir) if runs_dir is not None
                         else self.out_dir.parent / "runs")
        self.audit_agent = AuditAgent(self.schema, self.corpus)
        self.run_id = uuid.uuid4().hex[:12]

    # -- per-chapter stages -------------------------------------------------
    def _generate_chapter(self, entry: dict) -> dict:
        ingested = ingest_chapter(self.manual_dir, entry)
        self.checkpoints.save(entry["chapter_id"], "EXTRACTED",
                              ingested["input_sha256"], run_id=self.run_id)
        parsed = parse_chapter(ingested)
        agent = GenerateAgent(self.corpus, self.provider, run_id=self.run_id)
        result = agent.generate(parsed, top_k=self.top_k)
        chapter = result["chapter"]
        chapter_path = self.out_dir / f"{entry['chapter_id']}.json"
        chapter_path.write_text(json.dumps(chapter, indent=2, sort_keys=True),
                                encoding="utf-8")
        self.checkpoints.save(entry["chapter_id"], "GENERATED",
                              ingested["input_sha256"],
                              output_sha256=hash_json(chapter),
                              run_id=self.run_id)
        return {"chapter": chapter, "parsed": parsed,
                "generation_report": result["report"],
                "input_sha256": ingested["input_sha256"]}

    def _audit_chapter(self, chapter_id: str, chapter: dict,
                       rule_order: list[str], input_sha256: str) -> dict:
        audit = self.audit_agent.audit(chapter, rule_order=rule_order)
        retrieval = None
        score = score_chapter(audit, retrieval)
        audit_path = self.out_dir / f"{chapter_id}.audit.json"
        audit_path.write_text(
            json.dumps({"audit": audit, "score": score}, indent=2, sort_keys=True),
            encoding="utf-8")
        state = "PASSED" if audit["passed"] else "FAILED"
        self.checkpoints.save(chapter_id, state, input_sha256,
                              output_sha256=hash_json(chapter),
                              run_id=self.run_id, score=score["aggregate"],
                              audit_errors=audit["errors"])
        return {"audit": audit, "score": score}

    # -- run ----------------------------------------------------------------
    def run(self, mode: str = "both", chapter_filter: str | None = None,
            resume: bool = False, force: bool = False) -> dict:
        """Run the pipeline. Returns the run report (also written to disk)."""
        started_at = now_iso()
        started_mono = time.monotonic()
        chapter_durations: dict[str, float] = {}
        entries = list_chapters(self.manual_dir)
        if chapter_filter:
            entries = [e for e in entries if e["chapter_id"] == chapter_filter]
            if not entries:
                raise ValueError(f"unknown chapter {chapter_filter!r}")

        # CH-01's rule order is needed before auditing CH-03.
        rule_order: list[str] = []
        try:
            ch01 = ingest_chapter(self.manual_dir,
                                  [e for e in list_chapters(self.manual_dir)
                                   if e["chapter_id"] == "CH-01"][0])
            rule_order = parse_chapter(ch01).get("rule_order", [])
        except (IngestError, IndexError):
            rule_order = []

        chapters: dict[str, dict] = {}
        provider_error = False

        for entry in entries:
            cid = entry["chapter_id"]
            chapter_start = time.monotonic()
            record: dict[str, object] = {"chapter_id": cid, "state": "NOT_STARTED"}
            chapters[cid] = record
            try:
                ingested = ingest_chapter(self.manual_dir, entry)
            except IngestError as exc:
                record.update(state="FAILED", error=str(exc))
                self.checkpoints.save(cid, "FAILED", "", run_id=self.run_id,
                                      audit_errors=[str(exc)])
                chapter_durations[cid] = time.monotonic() - chapter_start
                continue
            input_hash = ingested["input_sha256"]

            skip, reason = self.checkpoints.should_skip(cid, input_hash, force=force)
            if resume and skip:
                record.update(state="SKIPPED", skipped_reason=reason,
                              checkpoint=self.checkpoints.load(cid))
                # Re-read the existing outputs for the report.
                chapter_path = self.out_dir / f"{cid}.json"
                audit_path = self.out_dir / f"{cid}.audit.json"
                if chapter_path.is_file():
                    record["chapter"] = json.loads(chapter_path.read_text())
                if audit_path.is_file():
                    saved = json.loads(audit_path.read_text())
                    record["audit"] = saved["audit"]
                    record["score"] = saved["score"]
                    record["state"] = "PASSED" if saved["audit"]["passed"] else "FAILED"
                chapter_durations[cid] = time.monotonic() - chapter_start
                continue

            do_generate = mode in ("generate", "both")
            do_audit = mode in ("audit", "both")

            if do_generate:
                try:
                    gen = self._generate_chapter(entry)
                    record.update(gen)
                    record["state"] = "GENERATED"
                except ProviderError as exc:
                    provider_error = True
                    record.update(state="SKIPPED",
                                  error=f"provider error: {exc}")
                    self.checkpoints.save(cid, "SKIPPED", input_hash,
                                          run_id=self.run_id,
                                          audit_errors=[f"provider error: {exc}"])
                    chapter_durations[cid] = time.monotonic() - chapter_start
                    continue
                except (GenerationError, IngestError) as exc:
                    record.update(state="FAILED", error=str(exc))
                    self.checkpoints.save(cid, "FAILED", input_hash,
                                          run_id=self.run_id,
                                          audit_errors=[str(exc)])
                    chapter_durations[cid] = time.monotonic() - chapter_start
                    continue

            if do_audit:
                chapter_path = self.out_dir / f"{cid}.json"
                if "chapter" not in record:
                    if not chapter_path.is_file():
                        record.update(state="SKIPPED",
                                      error="no generated chapter JSON to audit")
                        chapter_durations[cid] = time.monotonic() - chapter_start
                        continue
                    record["chapter"] = json.loads(chapter_path.read_text())
                    if "input_sha256" not in record:
                        record["input_sha256"] = input_hash
                result = self._audit_chapter(
                    cid, record["chapter"], rule_order,
                    record.get("input_sha256", input_hash))
                record.update(result)
                record["state"] = "PASSED" if result["audit"]["passed"] else "FAILED"
            chapter_durations[cid] = time.monotonic() - chapter_start

        scores = [c["score"] for c in chapters.values() if "score" in c]
        gate = publication_gate(scores)
        static_ok, static_missing = check_static_sources(self.corpus)

        exit_code = EXIT_OK
        if provider_error:
            exit_code = EXIT_PROVIDER_ERROR
        elif mode in ("audit", "both") and (not gate["publishable"] or not static_ok):
            exit_code = EXIT_AUDIT_FAIL

        report = {
            "pipeline_version": __version__,
            "run_id": self.run_id,
            "mode": mode,
            "provider": self.provider.name,
            "model": self.provider.model,
            "manual_dir": str(self.manual_dir),
            "chapters": chapters,
            "scores": scores,
            "publication": gate,
            "static_sources_ok": static_ok,
            "static_sources_missing": static_missing,
            "exit_code": exit_code,
        }
        (self.out_dir / "run_report.json").write_text(
            json.dumps(report, indent=2, sort_keys=True, default=str),
            encoding="utf-8")
        (self.out_dir / "publication.json").write_text(
            json.dumps(gate, indent=2, sort_keys=True), encoding="utf-8")
        # Run history (Section 3D): one timestamped record per run in
        # runs/<run_id>.json. Recording must never break a run, so failures
        # here are reported on stderr and swallowed.
        try:
            finished_at = now_iso()
            # A repair attempt is a TARGETED run (--chapter CH-0X): one
            # chapter regenerated and re-audited on purpose. A full --force
            # rerun regenerates everything and is not a repair attempt.
            repair_chapters = {chapter_filter} if chapter_filter else set()
            source_versions = {doc.id: doc.version for doc in self.corpus.docs}
            record_path = self.runs_dir / f"{self.run_id}.json"
            run_record = build_run_record(
                report, started_at, finished_at,
                time.monotonic() - started_mono, chapter_durations,
                repair_chapters, source_versions,
                PROMPT_VERSION, MANUAL_VERSION)
            save_run_record(self.runs_dir, run_record)
            report["run_record"] = str(record_path)
        except Exception as exc:  # noqa: BLE001 - recording is best-effort
            print(f"warning: could not save run record: {exc}",
                  file=sys.stderr)
        return report
