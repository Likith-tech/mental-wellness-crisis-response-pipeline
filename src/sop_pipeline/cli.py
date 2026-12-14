"""CLI: python -m sop_pipeline --mode generate|audit|both|metrics|validate|compare|faults|fault [flags]

Modes:
  generate   ingest + parse + RAG + generate chapter JSON only
  audit      audit (+score) existing chapter JSON only
  both       generate then audit (default)
  metrics    aggregate run records in runs/ into Section 3D metrics
             (failure frequency by chapter / field path / prompt version /
             model-provider / stage, repair outcomes, source versions,
             publication rate, time-to-publish)
  validate   check manual/ before generation: files exist, page counts
             sane, hashes match the manifest, printed headings match the
             manifest, schema parses
  compare    diff two recorded runs: --run-a <id> --run-b <id> shows
             per-chapter score deltas and status changes
  faults     list the 13 fault-injection scenarios (spec section 2.1)
  fault      run one scenario live: --fault-id NN (01..13); exit 0 when
             the fault was detected as designed, 2 when it was not

Flags:
  --manual DIR        manual folder (default: manual)
  --out DIR           output folder for chapter JSON + reports (default: out)
  --checkpoints DIR   checkpoint folder (default: checkpoints)
  --corpus DIR        RAG corpus folder (default: rag_corpus)
  --schema FILE       chapter JSON Schema (default: schema/sop_chapter.schema.json)
  --runs-dir DIR      run-history folder (default: runs/ next to out/)
  --chapter CH-0X     target one chapter only (targeted repair / re-audit)
  --resume            continue from checkpoints; skip terminal chapters
  --force             ignore checkpoints and redo everything
  --provider mock|openai   LLM provider (default: mock; openai needs SOP_LLM_API_KEY)
  --top-k N           RAG results per chapter (default: 5)
  --run-a ID          first run id for --mode compare
  --run-b ID          second run id for --mode compare
  --fault-id NN       scenario id for --mode fault (01..13); the demo runs
                      against the standard project layout (manual/, 
                      rag_corpus/, schema/ under the project root derived
                      from --manual)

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
  python -m sop_pipeline --mode validate
  python -m sop_pipeline --mode metrics
  python -m sop_pipeline --mode compare --run-a <id> --run-b <id>
  python -m sop_pipeline --mode faults
  python -m sop_pipeline --mode fault --fault-id 05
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
    EXIT_AUDIT_FAIL,
    EXIT_BAD_INPUT,
    EXIT_OK,
    RAG_TOP_K_DEFAULT,
)
from .errors import BadInputError, PipelineError
from .faults import FAULTS, run_fault
from .metrics import compare_runs, format_comparison, format_metrics, summarize
from .pipeline import Pipeline
from .runlog import load_run_record, load_run_records
from .validate import validate_manual


def default_runs_dir(out_dir: str) -> Path:
    return Path(out_dir).parent / "runs"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sop_pipeline",
        description="Turn a folder of SOP chapter PDFs into structured, "
                    "audited, scored chapter JSON.")
    parser.add_argument("--mode",
                        choices=["generate", "audit", "both", "metrics",
                                 "validate", "compare", "faults", "fault"],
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
    parser.add_argument("--runs-dir", default=None,
                        help="run-history folder (default: runs/ next to out/)")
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
    parser.add_argument("--run-a", default=None,
                        help="first run id for --mode compare")
    parser.add_argument("--run-b", default=None,
                        help="second run id for --mode compare")
    parser.add_argument("--fault-id", default=None,
                        help="scenario id for --mode fault (01..13)")
    return parser


def _mode_metrics(args) -> int:
    runs_dir = args.runs_dir or default_runs_dir(args.out)
    records = load_run_records(runs_dir)
    if not records:
        print(f"no run records in {runs_dir} yet; run the pipeline first")
        return EXIT_OK
    print(format_metrics(summarize(records)))
    return EXIT_OK


def _mode_validate(args) -> int:
    result = validate_manual(args.manual, args.schema)
    for check in result["checks"]:
        mark = "ok  " if check["ok"] else "FAIL"
        detail = f" — {check['detail']}" if check["detail"] else ""
        print(f"[{mark}] {check['name']}{detail}")
    print(f"manual validation: {'PASSED' if result['ok'] else 'FAILED'}")
    return EXIT_OK if result["ok"] else EXIT_BAD_INPUT


def _fault_root(args) -> Path:
    """Project root for the fault demo: the parent of the manual folder
    when it holds a manifest, otherwise the working directory. The demo
    reads manual/, rag_corpus/ and schema/ from that root."""
    manual = Path(args.manual)
    if (manual / "MANIFEST.json").exists():
        return manual.resolve().parent
    return Path.cwd()


def _mode_faults(args) -> int:
    for fault in FAULTS:
        print(f"{fault['id']}  {fault['name']}")
        print(f"     expected: {fault['expected']}")
    return EXIT_OK


def _mode_fault(args) -> int:
    if not args.fault_id:
        print("error: --mode fault needs --fault-id NN (01..13)",
              file=sys.stderr)
        return EXIT_BAD_INPUT
    result = run_fault(args.fault_id, _fault_root(args))
    print(f"fault {result['fault_id']}: {result['name']}")
    print(f"  expected: {result['expected']}")
    print(f"  actual:   {result['actual']}")
    print(f"  result:   {'PASS' if result['passed'] else 'FAIL'}")
    if result.get("detail"):
        print(f"  note:     {result['detail']}")
    if result["name"] == "unknown fault":
        return EXIT_BAD_INPUT
    return EXIT_OK if result["passed"] else EXIT_AUDIT_FAIL


def _mode_compare(args) -> int:
    if not args.run_a or not args.run_b:
        print("error: --mode compare needs --run-a <id> and --run-b <id>",
              file=sys.stderr)
        return EXIT_BAD_INPUT
    runs_dir = args.runs_dir or default_runs_dir(args.out)
    rec_a = load_run_record(runs_dir, args.run_a)
    rec_b = load_run_record(runs_dir, args.run_b)
    if rec_a is None:
        print(f"error: no run record {args.run_a!r} in {runs_dir}",
              file=sys.stderr)
        return EXIT_BAD_INPUT
    if rec_b is None:
        print(f"error: no run record {args.run_b!r} in {runs_dir}",
              file=sys.stderr)
        return EXIT_BAD_INPUT
    print(format_comparison(compare_runs(rec_a, rec_b)))
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.mode == "metrics":
        return _mode_metrics(args)
    if args.mode == "validate":
        return _mode_validate(args)
    if args.mode == "compare":
        return _mode_compare(args)
    if args.mode == "faults":
        return _mode_faults(args)
    if args.mode == "fault":
        return _mode_fault(args)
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
            runs_dir=args.runs_dir,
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
