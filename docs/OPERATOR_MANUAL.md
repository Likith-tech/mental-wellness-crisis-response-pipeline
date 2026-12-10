# Operator Manual — SOP Pipeline

For the non-technical operator: how to run the pipeline, read its output,
and act on its results. No coding needed beyond the commands below. If a
step fails, read the section "When something goes wrong" before retrying.

## What this is

The pipeline turns the SOP manual — five chapter PDFs in `manual/` — into
five structured chapter files (`out/CH-01.json` … `out/CH-05.json`), checks
each one, scores it, and decides whether the whole SOP may be published.
You run it from a terminal in the project folder.

## Setup (once)

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

No API key is needed. The pipeline runs in mock mode by default, fully
offline.

## Everyday runs

```bash
# Full run: generate all chapters, then audit and score them.
python -m sop_pipeline --mode both

# Only generate (no audit), or only audit what was already generated.
python -m sop_pipeline --mode generate
python -m sop_pipeline --mode audit
```

After a run you will see one line per chapter, for example:

```
CH-01: PASSED  score=100.0
CH-02: PASSED  score=100.0
CH-03: PASSED  score=100.0
CH-04: PASSED  score=100.0
CH-05: PASSED  score=100.0
publication: ALLOWED (aggregate 100.0)
```

## Reading the result

| Line | Meaning | What to do |
|---|---|---|
| `CH-0X: PASSED score=100.0` | Chapter generated, audited, all checks passed. | Nothing. |
| `CH-0X: FAILED score=…` | Chapter generated but failed audit. The reason is printed under it (or in `out/CH-0X.audit.json`). | Fix the cause (see below), then repair that chapter only. |
| `CH-0X: SKIPPED (provider error: …)` | The provider timed out; the chapter was not generated. | Wait, then resume (below). Nothing was lost. |
| `publication: ALLOWED` | Every chapter passed and the aggregate is ≥ 70. | The SOP may be published. |
| `publication: BLOCKED` | At least one chapter failed, is missing, or the aggregate is below 70. | Do **not** publish. Fix the failed chapters first. |

Exit codes: `0` = success / publication allowed; `1` = bad input
(wrong folder, unknown chapter); `2` = audit failed / publication
blocked; `3` = provider error (run incomplete).

## Files you get

- `out/CH-01.json` … `out/CH-05.json` — one structured JSON file per chapter.
- `out/CH-01.audit.json` … — audit result + parameter scores per chapter.
  Open one to see exactly which check failed and why.
- `out/run_report.json` — the whole run: every chapter's state, scores,
  publication decision.
- `out/publication.json` — the publication decision alone.
- `checkpoints/CH-01.json` … — per-chapter checkpoints (state + hashes).
  You do not need to edit these; the pipeline reads and writes them.

## Resume after an interruption

If a run stops halfway (provider timeout, closed laptop, power cut),
just run it again with `--resume`. Finished chapters are skipped
(their checkpoints prove they are done); only the remaining chapters run.

```bash
python -m sop_pipeline --mode both --resume
```

## Repair one chapter

If only one chapter failed (for example CH-02 has a placeholder), fix the
cause — usually the source PDF or the corpus — then regenerate and
re-audit just that chapter. The other chapters are untouched.

```bash
python -m sop_pipeline --mode both --chapter CH-02 --force
```

Then run the full audit again to confirm publication is allowed:

```bash
python -m sop_pipeline --mode audit
```

## Rebuild the manual

If the SOP manual itself changes, rebuild its PDFs first, then re-run.
The pipeline detects that the PDFs changed (their hashes no longer match
the checkpoints) and regenerates the affected chapters automatically.

```bash
python scripts/build_manual.py
python -m sop_pipeline --mode both --resume
```

## Web UI

```bash
python app.py
```

Open http://127.0.0.1:5000. The page lets you run the pipeline, see the
chapter table and publication status, open a chapter's JSON, and view one
chapter's RAG evidence. It runs the same pipeline as the command line.

## When something goes wrong

| Symptom | Likely cause | Action |
|---|---|---|
| `error: manual directory not found` | Wrong folder / wrong working directory. | `cd` into the project root and retry. |
| `error: MANIFEST.json not found` | The manual was not built. | Run `python scripts/build_manual.py`, then retry. |
| A chapter FAILED with `unresolved placeholders` | The source text (or a provider fault) left a `[TODO]` in a required field. | Find the placeholder in the chapter PDF or corpus, fix the source, repair that chapter (`--chapter CH-0X --force`). |
| A chapter FAILED with `unsupported claim` | A number or law section in the chapter has no matching evidence. | Check the corpus: the source must exist, be current, and be in jurisdiction. Do not invent a citation. |
| A chapter FAILED with `cross-chapter contradiction` | CH-03's steps do not follow CH-01's emergency sequencing rule. | Fix CH-03's step order in the manual (stay → call 112 → counsellor → document), rebuild, repair CH-03. |
| A chapter FAILED with `static sources: … missing` | A required corpus file is missing or marked superseded. | Restore the file in `rag_corpus/` (see `docs/SOURCES.md` for the list). |
| `provider error` / exit code 3 | The LLM provider timed out. | Retry with `--resume`. In mock mode this should not happen; if it does, check the machine and retry. |
| `publication: BLOCKED` | One or more chapters failed or are missing. | Read `out/run_report.json`, fix the failed chapters, re-run. Never publish a blocked SOP. |

## Rules that never change

1. **Never publish a BLOCKED SOP.** The gate exists because a missing or
   wrong step in a crisis SOP can harm someone.
2. **Never invent a helpline number, law section or citation.** If a
   source cannot be verified, leave the claim out and let the audit fail
   loudly.
3. **Never edit `out/*.json` by hand to make a chapter pass.** Fix the
   source (manual or corpus) and re-run; the checkpoint hash will prove
   the output matches the input.
4. **Never put real student, patient or personal data in the manual,
   corpus or tests.** Everything here is synthetic.
