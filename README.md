# SOP Pipeline — Engineering College Mental Wellness Crisis Response SOP

A Python pipeline that turns an authoritative SOP manual — a folder of SOP
chapter PDFs in a fixed order — into structured, audited, scored SOP chapter
JSON. Built for the Johan Brown "Pipeline & Agents — Applied AI / Python
Engineering Internship" technical assessment (100 points, deadline
14 Dec 2026, 11:59 PM IST). Mock LLM provider by default, so everything
runs offline with no API key.

## What it does in 60 seconds

```bash
bash scripts/demo.sh
```

In ~12 seconds the demo rebuilds the SOP manual, validates it, runs all
111 tests, runs the full mock pipeline (all 5 chapters PASSED, 100.0,
publication ALLOWED), repairs CH-03 in isolation, resumes a second run,
prints failure metrics across the recorded runs, runs a live
fault-injection scenario, compares two runs, and smoke-tests the web UI
with real HTTP requests. That is the whole story.

## What it does

1. **Ingest** — reads `manual/` in its fixed order (`MANIFEST.json`) and
   extracts PDF text **one page at a time** with pypdf, keeping page order
   and page boundaries.
2. **Parse** — extracts the chapter number + title from the printed heading,
   splits numbered sections, pulls out operational steps and unresolved
   placeholders, and reads the emergency sequencing rule out of CH-01.
3. **RAG** — retrieves evidence from local authored corpora (legal, public
   health, institutional, templates) with TF-IDF + authority boost,
   metadata filters, page/section provenance and citation validation.
   No adequate evidence → the pipeline **abstains**; it never invents
   evidence. Instruction-like retrieved text is **quarantined**, never
   followed, never cited.
4. **Generate** — a provider (mock by default, deterministic) rebuilds each
   chapter in the required JSON schema (`schema/sop_chapter.schema.json`,
   the safety-critical appendix of the manual).
5. **Audit + score** — validators check schema conformance, required
   fields, evidence grounding, placeholders, cross-chapter consistency
   (CH-03 must follow CH-01's emergency sequencing rule), static-source
   completeness, clarity and safety. A 9-parameter rubric totals exactly
   100; hard-fail gates block publication.
6. **Checkpoint / resume** — per-chapter checkpoints (JSON + SHA-256
   hashes), idempotent re-runs, stale-checkpoint detection, resume after
   an interrupted run, targeted repair of one chapter.
7. **Publication gate** — the SOP publishes only when every chapter passes
   and the aggregate score is ≥ 70. A failure is reported, never hidden
   behind an average.
8. **Run history + metrics (Section 3D as working code)** — every run
   appends a timestamped record to `runs/`. `--mode metrics` prints
   failure frequency by chapter, by field path, by prompt version, by
   model/provider, by stage, repair attempts/outcomes, source versions
   used, publication rate and time-to-publish. `--mode compare --run-a
   <id> --run-b <id>` shows per-chapter score deltas and status changes
   between two recorded runs.
9. **Manual validation** — `--mode validate` checks `manual/` before
   generation: every PDF in `MANIFEST.json` exists, page counts are
   sane, chapter numbers/titles match the manifest, hashes match, and
   the schema file parses.
10. **Fault-injection demo** — all 13 assessment scenarios (§2.1) are
    runnable live from the CLI (`--mode faults` / `--mode fault
    --fault-id 05`) or from the web UI, and each one reports whether
    the system detected the fault as designed.

## How the pieces fit together

```
manual/*.pdf ──► ingest (page-by-page) ──► parse (chapter, steps, rule)
                        │                              │
              validate ─┘                              ▼
                 rag_corpus/*.md ──► RAG (TF-IDF + authority boost,
                 │   retrieve evidence / abstain / quarantine   │
                 ▼                                              ▼
           providers: mock (default) / OpenAI ──► generate (JSON)
                                                              │
                                               audit (8 validators)
                                                              │
                                          scoring (9 params = 100)
                                                              │
                                    checkpoint/resume ──► publication gate
                                                              │
                                        runs/*.json ──► metrics / compare
                                                              │
                                              Flask web UI (app.py)
```

## Quickstart (5 minutes)

```bash
git clone <repo-url>
cd johan-brown-assessment
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt   # pinned versions; Python 3.10+
python -m unittest discover -s tests        # 106 tests, all offline
python -m sop_pipeline --mode both         # full pipeline, mock mode
```

Expected output: all 5 chapters PASSED, score 100.0, publication ALLOWED,
exit code 0. Outputs land in `out/` (`CH-01.json` … `CH-05.json`,
`*.audit.json`, `run_report.json`, `publication.json`), checkpoints in
`checkpoints/`, and a run record in `runs/`.

## Try the other modes

```bash
python -m sop_pipeline --mode generate            # generation only
python -m sop_pipeline --mode audit               # audit only
python -m sop_pipeline --mode both --resume       # resume; skips finished chapters
python -m sop_pipeline --mode both --chapter CH-03 --force   # targeted repair
python -m sop_pipeline --mode both --provider openai         # real LLM (needs SOP_LLM_API_KEY)
python -m sop_pipeline --mode validate            # check manual/ + schema before generating
python -m sop_pipeline --mode metrics             # Section 3D failure metrics over runs/
python -m sop_pipeline --mode compare --run-a <id> --run-b <id>  # score deltas between runs
python -m sop_pipeline --mode faults              # list the 13 fault-injection scenarios
python -m sop_pipeline --mode fault --fault-id 05 # run one scenario live
python -m sop_pipeline --help                    # every flag + exit codes
```

Exit codes: **0** success / publication allowed · **1** bad input ·
**2** audit hard-fail / publication blocked · **3** provider error
(timeout / retry exhaustion).

## Continuous integration

`.github/workflows/ci.yml` runs on every push: Python 3.12, pinned
requirements, rebuild the manual, the full test suite, the full mock
pipeline, and a `--mode validate` check — and the build **fails if
publication is not ALLOWED**. See `docs/DEVELOPER_MANUAL.md` for the
steps it mirrors.

## Submission helper

```bash
bash scripts/make_submission_zip.sh   # builds sop-pipeline-submission.zip
```

The ZIP contains the full repo source (excluding `.venv`, `out/`,
`checkpoints/`, `runs/`, `.git`, `__pycache__`). The script prints the
full git commit SHA if this is a local checkout, otherwise the repo
commits page, plus the GitHub archive URL
`https://github.com/Likith-tech/mental-wellness-crisis-response-pipeline/archive/refs/heads/main.zip`
— upload the ZIP to a file host and paste that link as form field 2.3.

## The SOP manual (authored here — no manual was provided)

`manual/` holds the "Engineering College Mental Wellness Crisis Response
SOP" v1.0.0, built by `scripts/build_manual.py` (reportlab):

| Chapter | Title |
|---|---|
| CH-01 | Scope, Definitions and Emergency Sequencing Rule |
| CH-02 | Identification and Triage |
| CH-03 | Immediate Response and Escalation |
| CH-04 | Roles, Communication and Documentation |
| CH-05 | Aftercare, Review and Improvement |
| Appendix A | SOP Chapter JSON Schema (safety-critical) |

CH-01 states the binding emergency sequencing rule — stay with the
person, call 112, contact the counsellor, document last — and CH-03's
steps are checked against it at audit time. Every helpline number and
legal citation in the manual was verified live against its authoritative
source; see `docs/SOURCES.md`. Rebuild the manual any time with:

```bash
python scripts/build_manual.py
```

## Web UI

```bash
python app.py            # http://127.0.0.1:5000
```

Run generate/audit from the browser, view chapter JSON, scores,
publication status and one chapter's RAG evidence. The upgraded UI adds,
on the same page and the same API: a **rubric score bar per parameter**
for the selected chapter, the **evidence list with provenance** (source,
provision, URL, date), a **fault-injection demo** (one button per
scenario, run it live and see pass/fail), a **run-history section**
with metrics and a two-run compare, and **download buttons** for
chapter JSON and the run report. The UI calls the same pipeline code as
the CLI — no duplicated logic.

New API routes (the old ones are unchanged): `GET /api/runs`,
`GET /api/runs/<id>`, `GET /api/metrics`, `GET /api/compare?run_a=…&run_b=…`,
`GET /api/faults`, `POST /api/fault`, `GET /api/download/chapter/<id>`,
`GET /api/download/report`.

**Deploy (Render free tier):** push the repo to GitHub, then in Render
choose New → Web Service → pick the repo. `render.yaml` fills in the
build/start commands. No API key is needed; the app runs in mock mode.
To use the real LLM provider on Render, set `SOP_LLM_API_KEY` in the
service's environment variables (never commit a key).

## Real LLM provider

The OpenAI-compatible provider (`src/sop_pipeline/providers.py`,
`OpenAIProvider`) is genuinely wired: chat-completions over HTTPS with
timeout + retries, model/endpoint from env vars. It is **not** a stub —
but it is never required. Configure it in `.env` (see `.env.example`):

```bash
SOP_LLM_API_KEY=sk-...
SOP_LLM_BASE_URL=https://api.openai.com/v1   # optional
SOP_LLM_MODEL=gpt-4o-mini                    # optional
python -m sop_pipeline --mode both --provider openai
```

No key was available during development, so the clean-run log records
mock-mode runs; the real-provider path is code-verified only (see
`docs/CLEAN_RUN_LOG.md`).

## Tests

```bash
python -m unittest discover -s tests -v
```

106 tests, all offline, stdlib `unittest` only: ingest/parse, RAG
(filters, abstention, quarantine, citation validation), generation +
audit, scoring rubric, checkpoints/resume, CLI exit codes, web UI, and
**all 13 fault-injection scenarios** from the assessment spec section
2.1 (`tests/test_faults.py`): malformed/truncated JSON, repeated
placeholder, unsupported claim, RAG no-evidence, conflicting/superseded/
out-of-jurisdiction sources, malicious retrieved text, static-source
conflict/stale version, provider timeout, resume, audit failure without
stopping unrelated work, chapter/SOP continuation, cross-chapter
contradiction, publication gate.

New in this upgrade: `tests/test_metrics.py` (run records, Section 3D
aggregation, compare, field-path extraction, synthetic run records),
`tests/test_validate.py` (valid manual passes; missing PDF, wrong title,
hash mismatch, missing appendix, bad schema), `tests/test_fault_demo.py`
(the 13 scenarios run live through `sop_pipeline.faults`),
`tests/test_web_upgrades.py` (new endpoints, downloads, evidence
provenance).

## Demo video script

```bash
bash scripts/demo.sh     # whole story end-to-end in under 3 minutes
```

## Project layout

```
manual/                 SOP manual PDFs + MANIFEST.json (fixed order)
schema/                 sop_chapter.schema.json (safety-critical appendix)
rag_corpus/             legal / public_health / institutional / templates
src/sop_pipeline/       ingest, parse, schema, rag, providers, generate,
                        audit, scoring, checkpoint, pipeline, cli,
                        runlog, metrics, validate, faults
scripts/                build_manual.py, add_keywords.py, demo.sh,
                        make_submission_zip.sh
tests/                  unittest suite (106 tests)
docs/                   OPERATOR_MANUAL, DEVELOPER_MANUAL (incl. 1A–1H
                        design answers + ADR), FORM_ANSWERS_DRAFT,
                        SOURCES, CLEAN_RUN_LOG
.github/workflows/      ci.yml (tests + full mock run + publication gate)
ai_interaction_log/     AI disclosure (transcripts added before submission)
app.py / templates/     Flask web UI (same pipeline code as the CLI)
out/ / checkpoints/     generated outputs (gitignored, regenerable)
runs/                   timestamped run records, one JSON per run
                        (gitignored, powers metrics + compare)
```

## What is implemented / what remains incomplete

**Implemented:** everything in the assessment spec — PDF ingest
page-by-page, chapter extraction, JSON per schema, RAG with provenance +
abstention + quarantine, audit validators, 100-point rubric with
hard-fail gates + publication gate, checkpoint/resume + targeted repair,
CLI modes + exit codes, all 13 fault-injection tests passing, Flask web
UI on the same pipeline, Render deploy files, full manuals, form-answer
drafts, clean-environment run log — **plus** run history with Section 3D
metrics and run compare, manual validation mode, a live fault-injection
demo (CLI and web UI), rubric score bars + evidence provenance + downloads
in the web UI, CI that fails unless publication is ALLOWED, and a
submission-ZIP helper.

**Not done / honestly incomplete:**
- The **real LLM provider has not been run end-to-end** (no API key was
  available). It is implemented and code-verified; a real run is still
  needed before claiming it in the form. Mock mode is the verified path.
- The **demo video has not been recorded** — `scripts/demo.sh` runs the
  whole story so the video can be recorded from it.
- The **form has not been filled or submitted** and no GitHub repo has
  been created — those steps belong to the candidate (Likith), with the
  drafts in `docs/FORM_ANSWERS_DRAFT.md`.
- **AI conversation transcripts** are not yet in `ai_interaction_log/`
  (see `ai_interaction_log/README.md`); they are added from the real
  build conversation before submission. Nothing is fabricated.

## Safety

This project is a **document pipeline**, not a crisis-response service.
The SOP text is synthetic and non-diagnostic; crisis cases route to
human helplines with a disclaimer. No real student, patient, personal or
confidential data is used anywhere. The pipeline never diagnoses anyone
and never replaces professional help.
