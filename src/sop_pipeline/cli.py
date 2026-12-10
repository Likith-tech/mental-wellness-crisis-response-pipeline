"""CLI: python -m sop_pipeline --mode generate|audit|both [flags]

Modes:
  generate   ingest + parse + RAG + generate chapter JSON only
  audit      audit (+score) existing chapter JSON only
  both       generate then audit (default)

Flags:
  --manual DIR        manual folder (default: manual)
  --out DIR           output folder for chapter JSON + reports (default: out)
  --checkpoints DIR   checkpoint folder (default: checkpoints)
  --corpus DIR        RAG corpus folder (default: rag_corpus)
  --schema FILE       chapter JSON Schema (default: schema/sop_chapter.schema.json)
  --chapter CH-0X     target one chapter only (targeted repair / re-audit)
  --resume            continue from checkpoints; skip terminal chapters
  --force             ignore checkpoints and redo everything
  --provider mock|openai   LLM provider (default: mock; openai needs SOP_LLM_API_KEY)
  --top-k N           RAG results per chapter (default: 5)

Exit codes:
  0  success; publication allowed (or audit clean)
  1  bad input (missing manual/schema/corpus, unknown chapter, bad flags)
  2  audit hard-fail / publication blocked (run completed, gate failed)
  3  provider error (timeout / retry exhaustion; run incomplete)

Examples:
  python -m sop_pipeline --mode both
  python -m sop_pipeline --mode generate --provider mock
  python -m sop_pipeline --mode audit
  python -m sop_pipeline --mode both --resume
  python -m sop_pipeline --mode both --chapter CH-03
  python -m sop_pipeline --mode generate --chapter CH-02 --force
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import (
    DEFAULT_CHECKPOINT_DIR,
    DEFAULT_CORPUS_DIR,
    DEFAULT_MANUAL_DIR,
    DEFAULT_OUT_DIR,
    DEFAULT_SCHEMA_PATH,
    EXIT_BAD_INPUT,
    EXIT_OK,
    RAG_TOP_K_DEFAULT,
)
from .errors import BadInputError, PipelineError
from .pipeline import Pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sop_pipeline",
        description="Turn a folder of SOP chapter PDFs into structured, "
                    "audited, scored chapter JSON.")
    parser.add_argument("--mode", choices=["generate", "audit", "both"],
                        default="both",
                        help="pipeline mode (default: both)")
    parser.add_argument("--manual", default=DEFAULT_MANUAL_DIR,
                        help="manual folder with MANIFEST.json (default: manual)")
    parser.add_argument("--out", default=DEFAULT_OUT_DIR,
                        help="output folder (default: out)")
    parser.add_argument("--checkpoints", default=DEFAULT_CHECKPOINT_DIR,
                        help="checkpoint folder (default: checkpoints)")
    parser.add_argument("--corpus", default=DEFAULT_CORPUS_DIR,
                        help="RAG corpus folder (default: rag_corpus)")
    parser.add_argument("--schema", default=DEFAULT_SCHEMA_PATH,
                        help="chapter JSON Schema (default: schema/sop_chapter.schema.json)")
    parser.add_argument("--chapter", default=None,
                        help="target one chapter only, e.g. CH-03")
    parser.add_argument("--resume", action="store_true",
                        help="continue from checkpoints; skip terminal chapters")
    parser.add_argument("--force", action="store_true",
                        help="ignore checkpoints and redo everything")
    parser.add_argument("--provider", choices=["mock", "openai"], default="mock",
                        help="LLM provider (default: mock)")
    parser.add_argument("--top-k", type=int, default=RAG_TOP_K_DEFAULT,
                        help="RAG results per chapter (default: 5)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.top_k < 1:
        print("error: --top-k must be at least 1", file=sys.stderr)
        return EXIT_BAD_INPUT
    if args.chapter and not args.chapter.startswith("CH-0"):
        print(f"error: bad chapter id {args.chapter!r} (use CH-01..CH-05)",
              file=sys.stderr)
        return EXIT_BAD_INPUT
    try:
        pipeline = Pipeline(
            manual_dir=args.manual,
            out_dir=args.out,
            checkpoint_dir=args.checkpoints,
            corpus_dir=args.corpus,
            schema_path=args.schema,
            provider_name=args.provider,
            top_k=args.top_k,
        )
        report = pipeline.run(mode=args.mode, chapter_filter=args.chapter,
                              resume=args.resume, force=args.force)
    except (BadInputError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT

    # Human-readable summary (machine-readable report is out/run_report.json).
    print(f"run {report['run_id']}  mode={report['mode']}  "
          f"provider={report['provider']} ({report['model']})")
    for cid, chapter in report["chapters"].items():
        state = chapter.get("state", "?")
        line = f"  {cid}: {state}"
        if "score" in chapter:
            line += f"  score={chapter['score']['aggregate']}"
        if chapter.get("error"):
            line += f"  ({chapter['error']})"
        if chapter.get("skipped_reason"):
            line += f"  ({chapter['skipped_reason']})"
        print(line)
    pub = report["publication"]
    print(f"publication: {'ALLOWED' if pub['publishable'] else 'BLOCKED'} "
          f"(aggregate {pub['aggregate']})")
    for reason in pub["reasons"]:
        print(f"  - {reason}")
    if not report["static_sources_ok"]:
        print("static sources missing: "
              + "; ".join(report["static_sources_missing"]))
    print(f"report: {Path(args.out) / 'run_report.json'}")
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
