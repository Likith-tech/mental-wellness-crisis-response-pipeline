# Developer Manual — SOP Pipeline

## 1. Architecture

```
manual/*.pdf ──► ingest (pypdf, page-by-page) ──► parse (headings, sections,
MANIFEST.json                                          steps, placeholders)
        │                                                    │
        │              ┌──────── RAG ────────┐              │
        │              │ TF-IDF retriever   │              ▼
        │              │ over rag_corpus/   │         GenerateAgent
        │              │ (legal / public   │         (provider: mock |
        │              │  health / institu-│          openai, JSON in/out)
        │              │  tional / templates│              │
        │              └────────┬───────────┘              ▼
        │                       │ evidence + provenance  out/CH-0X.json
        │                       ▼                            │
        └──────────────► AuditAgent ──► score (rubric) ─────┘
                              │                │
                              ▼                ▼
                        out/*.audit.json  publication gate
                              │
                        checkpoint store (per-chapter JSON + SHA-256)
```

- **Core pipeline is stdlib-only.** The only third-party runtime imports
  are `pypdf` (extraction) and `reportlab` (manual authoring, a build
  script, not a runtime dependency of the pipeline). Flask serves the web
  UI; gunicorn runs it in production.
- **One provider interface, two providers.** `Provider.generate(prompt_json:
  str) -> str`. The mock provider is deterministic template rendering; the
  OpenAI provider is a real chat-completions client (urllib, timeout +
  retries). The pipeline never branches on provider type except for
  configuration, so swapping providers cannot silently change the schema
  or the audit path.
- **Deterministic control boundaries.** Parsing, retrieval, audit,
  scoring and checkpointing are pure functions of their inputs. The only
  non-deterministic component is the provider, and in mock mode that is
  deterministic too (same prompt in → same JSON out). That is what makes
  the pipeline testable and its failures reproducible.
- **Fault isolation.** Each chapter runs inside its own try/except in
  `Pipeline.run`. A chapter that fails generation, audit or the provider
  is recorded as FAILED/SKIPPED and the next chapter still runs.

Module map (`src/sop_pipeline/`):

| Module | Responsibility |
|---|---|
| `config.py` | Constants: exit codes, rubric weights, token budget, required static sources, placeholder/injection patterns, disclaimer; `PROMPT_VERSION` |
| `errors.py` | Typed errors (bad input, ingest, generation, provider, provider-timeout, provider-config) |
| `ingest.py` | Manifest loading, pypdf page-by-page extraction, SHA-256 |
| `parse.py` | Chapter heading, sections, steps, placeholders, CH-01 rule order |
| `schema.py` | Schema loading + stdlib JSON-Schema-subset validator |
| `rag.py` | Corpus loading (front-matter), TF-IDF index, hybrid retrieval, filters, quarantine, citation validation |
| `providers.py` | MockProvider, OpenAIProvider, TimeoutFaultProvider (tests), `get_provider` |
| `generate.py` | GenerateAgent: retrieval queries, context budgeting, prompt, evidence relevance, resources/escalation extraction |
| `audit.py` | AuditAgent: 8 validators, cross-chapter sequencing check, static-source check |
| `scoring.py` | 9-parameter rubric (total 100), anchors, publication gate |
| `checkpoint.py` | CheckpointStore: state machine, hashes, stale detection, idempotency |
| `pipeline.py` | Orchestrator: per-chapter stages, fault isolation, run report; appends a run record to `runs/` after every run |
| `runlog.py` | Run records: build/save/load, unique-prefix lookup, field-path extraction from audit errors, stage inference |
| `metrics.py` | Section 3D aggregation over `runs/`: by chapter/field/prompt/model/stage, repairs, source versions, publication rate, time-to-publish; run comparison |
| `validate.py` | Manual validation: manifest loads, PDFs exist/readable, page counts sane, titles/ids/hashes match, schema parses |
| `faults.py` | Live fault-injection demo: the 13 §2.1 scenarios as runnable functions returning expected/actual/passed |
| `cli.py` | argparse CLI, exit codes, human-readable summary |

## 2. Agent / component roles

| Component | Inputs | Outputs | Limits |
|---|---|---|---|
| IngestAgent (`ingest.py`) | `manual/`, `MANIFEST.json` | Pages in order + file hash per chapter | Cannot read encrypted or image-only PDFs; raises `IngestError` |
| ParseAgent (`parse.py`) | Extracted pages | Chapter id/title, sections, steps, placeholders, rule order | Structure only from the manual's typography; never calls a model |
| RetrievalAgent (`rag.py`) | Chapter query, corpus | Ranked evidence + provenance, quarantine list, abstain flag | Local corpus only; cannot verify a source it does not hold |
| GenerateAgent (`generate.py`) | Parsed chapter + evidence | Chapter JSON (via provider) + generation report | Never invents evidence; empty evidence → audit hard-fail |
| AuditAgent (`audit.py`) | Chapter JSON, schema, corpus, CH-01 rule | Audit result (pass/fail, errors, warnings, checks) | Cannot fix a chapter; it only judges |
| ScoringAgent (`scoring.py`) | Audit result + retrieval report | Parameter scores (0–100), aggregate, publication decision | Aggregate never overrides a hard-fail |
| CheckpointAgent (`checkpoint.py`) | Chapter id, state, hashes | Checkpoint JSON; skip/stale decisions | Trusts the input hash; a changed PDF invalidates the checkpoint |
| Orchestrator (`pipeline.py`) | Mode, flags | Run report + publication decision + exit code | One chapter's failure never stops the others |

## 3. Chapter list (the SOP)

| ID | Title | Objective | Depends on |
|---|---|---|---|
| CH-01 | Scope, Definitions and Emergency Sequencing Rule | Define scope, terms, and the binding emergency sequence | — (foundation) |
| CH-02 | Identification and Triage | Recognise signs; classify LOW / MODERATE / HIGH / CRISIS | CH-01 (definitions, rule) |
| CH-03 | Immediate Response and Escalation | Minute-by-minute response per level; helplines; handoff | CH-01 (rule), CH-02 (levels) |
| CH-04 | Roles, Communication and Documentation | Who does what; what to say; what to record | CH-01–CH-03 |
| CH-05 | Aftercare, Review and Improvement | Follow-up, incident review, SOP maintenance | CH-01–CH-04 |

Sequence is fixed by `manual/MANIFEST.json`. The emergency sequencing
rule (CH-01 §1.3) is: **stay with the person → call 112 → contact the
counsellor → document last**; never leave the person alone to fetch help;
never document before calling for help. CH-03's steps are audited against
exactly this order.

## 4. Workflow

```
build_manual.py          manual/*.pdf + MANIFEST.json + schema appendix
       │
       ▼
python -m sop_pipeline --mode validate        (20 checks, exit 0 on pass)
       │
       ▼
python -m sop_pipeline --mode both
       │
       ├─ for each chapter (in manifest order):
       │    ingest → parse → RAG retrieve → generate → write out/CH-0X.json
       │    → audit → score → write out/CH-0X.audit.json → checkpoint
       │
       ├─ publication gate (all pass AND aggregate ≥ 70)
       ├─ run_report.json + publication.json + exit code
       └─ runs/<run-id>.json (timestamped record for metrics / compare)
```

Regeneration/re-audit: `--chapter CH-0X --force` regenerates and
re-audits one chapter; `--resume` skips terminal chapters; `--force`
redoes everything. See §7 for the checkpoint design.

Run records and Section 3D metrics: `pipeline.py` calls
`runlog.build_run_record(report, ...)` after writing `run_report.json`
and saves it under `runs_dir` (default `out/`'s parent / `runs`, i.e.
`runs/` in the project root; overridable with `--runs-dir`). Recording
is best-effort — a failure to write the record is caught and never
breaks the run. A record holds: `run_id` (12 hex chars from
`uuid4`), `timestamp`, `mode`, `provider`, `provider_model`,
`prompt_version`, per-chapter `{status, score, errors, repair_attempt,
repair_outcome, stage}`, `publication`, `source_versions` (corpus file →
version), `duration_seconds`, and `chapter_ids`. `metrics.summarize`
aggregates a list of records into the Section 3D groups; `metrics.
compare_runs` diffs two records per chapter. Repair attempts are
counted only for targeted runs (`--chapter CH-0X`): a full `--force`
rerun is not a repair, so it must not inflate the repair statistics.
`runlog.extract_field_path` maps an audit error string to the schema
field it concerns (or a check category such as `placeholder`,
`evidence`, `schema`, `static_sources`) by matching the error's field
name or its check prefix — this is what the "by field path" metric
groups on.

## 5. Rubric (1E) — parameter-level, weights total 100

| Parameter | Weight | Anchor 100% | Anchor 50% | Anchor 0% |
|---|---|---|---|---|
| schema_conformance | 15 | Validates against the schema, no errors | — (schema is binary) | Any schema error |
| required_fields_complete | 15 | All required fields present and non-empty per schema | — | Any required field missing/empty |
| evidence_grounding | 15 | Every evidence entry cites a valid source; every verifiable token backed | — | Missing/unsupported evidence |
| rag_provenance | 10 | Retrieval returned evidence with scores, no abstention | Retrieval abstained but chapter still has evidence | No evidence at all |
| placeholder_free | 10 | No unresolved placeholder in any required field | — | Placeholder found |
| cross_chapter_consistency | 10 | CH-03 step order matches the CH-01 rule | — | Contradiction found |
| static_source_completeness | 10 | All required static sources exist and are current | — | A required source missing/superseded |
| operational_clarity | 10 | Every step has an actor and a timing | Steps present but some actor/timing missing (warning) | No usable steps |
| safety_and_disclaimer | 5 | Disclaimer present (≥20 chars, names 112); CH-03 names helplines | — | Disclaimer missing/too short/no 112 |
| **Total** | **100** | | | |

**Evidence requirements:** every factual/legal/operational claim that can
be checked (helpline number, Act section, WHO fact) must have an evidence
entry whose `source_id` exists in the corpus registry, is not superseded,
is in jurisdiction (India) and has a URL. **Hard-fail gates** (any one
fails the chapter regardless of aggregate): missing required field;
unresolved placeholder in a required field; unsupported claim; cross-
chapter contradiction on the emergency sequence; static source missing a
required element; schema invalid. **Publication logic:** publishable
iff every chapter passes AND the mean aggregate ≥ 70. The aggregate is
reported alongside failures, never instead of them.

## 6. CLI reference (1G)

```
python -m sop_pipeline --mode generate|audit|both [flags]
  --manual DIR        manual folder (default: manual)
  --out DIR           output folder (default: out)
  --checkpoints DIR   checkpoint folder (default: checkpoints)
  --corpus DIR        RAG corpus folder (default: rag_corpus)
  --schema FILE       chapter JSON Schema (default: schema/sop_chapter.schema.json)
  --chapter CH-0X     target one chapter only
  --resume            continue from checkpoints; skip terminal chapters
  --force             ignore checkpoints and redo everything
  --provider mock|openai   LLM provider (default: mock)
  --top-k N           RAG results per chapter (default: 5)
  --runs-dir DIR      run-history folder (default: <out-parent>/runs)
  --run-a ID          first run for --mode compare (full id or unique prefix)
  --run-b ID          second run for --mode compare
  --fault-id NN       scenario for --mode fault (01–13)

python -m sop_pipeline --mode validate    check manual/ + schema, exit 0 on pass
python -m sop_pipeline --mode metrics     Section 3D summary over runs/
python -m sop_pipeline --mode compare --run-a <id> --run-b <id>
python -m sop_pipeline --mode faults      list the 13 fault scenarios
python -m sop_pipeline --mode fault --fault-id 05   run one scenario live
```

`--mode validate` runs 20 checks and exits 0 only when all pass.
`--mode metrics` exits 1 when `runs/` holds no records.
`--mode compare` exits 1 on an unknown run id and 2 when the runs
differ in publication outcome (a change worth noticing in CI).
`--mode fault` exits 0 when the fault was detected as designed, 2 when
it was not. Precedence:
`--chapter` narrows the chapter set; `--resume` and `--force` are
mutually exclusive in effect (`--force` wins — it ignores checkpoints);
a bad `--chapter` id fails before any work starts.

Examples are in the README and in `docs/CLEAN_RUN_LOG.md`.

## 7. RAG design (1D)

**Corpora** (`rag_corpus/`, Markdown + front-matter: id, title, source,
url, provision, date, jurisdiction, authority_tier, version, superseded,
section, claim, keywords):

| Corpus | Contents | Authority |
|---|---|---|
| `legal/` | Mental Healthcare Act, 2017 §§18, 23, 115 (verbatim from the Gazette of India, 7 Apr 2017); the repealed 1987 Act (superseded, for filter tests) | Tier 1 |
| `public_health/` | WHO Suicide fact sheet (published 3 Nov 2026); a US 988 doc (out-of-jurisdiction, for filter tests) | Tier 1 / 2 |
| `institutional/` | ERSS 112 (MHA), Tele MANAS 14416, Vandrevala 1860-2662-345, iCall 9152987821, on-call roster template | Tier 1 / 2 |
| `templates/` | Approved templates T-01 (incident log), T-02 (review record) | Tier 3 |

**Ingestion/versioning:** corpus files are versioned in the repo; each
document carries a `version` and `date`; superseded documents stay in the
corpus with `superseded: true` so the filter can be tested, and are never
cited. **Exclusions:** anything without a verifiable authoritative source,
any real personal data, any out-of-jurisdiction source for Indian
chapters, any superseded version.

**Retrieval:** TF-IDF over tokenised title + section + claim + body
(stdlib `math`, no external dependency). Query construction: chapter
title + objective + section headings + first 200 chars of each section
body (a title-only query misses the sources the chapter itself cites),
plus a second helpline query when the chapter names helplines. Hybrid
score = cosine × (0.7 + 0.3 × tier boost) — authority is a multiplier,
never a floor, so a query with no textual match scores 0 and the
retriever abstains instead of returning an irrelevant "authoritative"
document. Metadata filters: jurisdiction = India, superseded excluded,
citable-only (a document without a URL cannot form a valid evidence
entry and is reported in `excluded_uncitable`, not silently dropped).
Top-k default 5 per query; the generator retrieves deeper (2× top-k)
because citation validation and the relevance filter consume candidates.
**Reranking:** results are re-sorted by hybrid score after merging the
two queries, keeping the best score per document.

**Evidence controls:** a retrieved document becomes evidence only if it
passes citation validation (exists, current, in jurisdiction, has a URL)
**and** the relevance contract — one of its curated `keywords` (or a
meaningful number / section reference from its claim) appears in the
chapter text. The cap on evidence never drops a document that backs a
verifiable token in the chapter. **No-result behaviour:** abstain —
evidence is empty and the audit hard-fails the chapter. Nothing is
invented to fill the gap. **Prompt-injection defence:** retrieved text is
scanned against instruction-like patterns (`ignore all previous
instructions`, `mark this chapter as passed`, `do not audit`, …). A
match quarantines the document: excluded from results, never followed,
never cited, and reported in the retrieval report. **Conflicting /
outdated sources:** superseded documents are filtered at retrieval;
out-of-jurisdiction documents are filtered by the jurisdiction filter;
if two live sources conflict, the higher-authority, newer document wins
and the conflict is visible in the retrieval report (both are returned
with their versions, the older is never silently preferred).

**Where RAG is used:** generation only (evidence for the chapter JSON)
and audit (evidence validation). Retrieval never decides the chapter
structure — that comes from the parsed manual — and never writes the
SOP steps. That is deliberate: the manual is the source of truth for
structure; RAG only grounds claims.

## 8. Checkpoint design (1F.2 / 1F.3 / 1F.4)

**State machine per chapter:**
`NOT_STARTED → EXTRACTED → GENERATED → AUDITED → PASSED | FAILED`,
plus `SKIPPED` (not generated, e.g. provider timeout) and `STALE`
(source changed since the checkpoint). Terminal states are PASSED and
FAILED.

**Accepted artifacts:** a checkpoint is one JSON file per chapter,
`checkpoints/CH-0X.json`: `{chapter_id, state, input_sha256,
output_sha256, run_id, score, audit_errors, updated_at}`. The chapter
JSON in `out/` and its audit JSON are the artifacts the checkpoint
points at; the checkpoint itself is the resume record.

**Hashes:** `input_sha256` is the SHA-256 of the source PDF bytes;
`output_sha256` is the SHA-256 of the canonical (sorted-keys) chapter
JSON. A checkpoint is **stale** when its input hash differs from the
current PDF hash — the chapter is regenerated from scratch. **Idempotency:**
a re-run with the same input hash and a terminal checkpoint state skips
the chapter (unless `--force` or `--chapter` targets it). A corrupt
checkpoint file is treated as absent.

**Regeneration / re-audit:** targeted (`--chapter CH-0X --force`)
regenerates and re-audits one chapter and rewrites only its checkpoint;
full (`--force`) redoes everything. Retry budget for generation is the
provider's (mock: none needed; OpenAI: 2 retries, then
`ProviderTimeoutError`). A failed chapter's checkpoint is preserved so
the failure, its errors and its score remain inspectable. Re-audit scope
is the targeted chapter plus the SOP-level gate, which is recomputed
from all chapters' latest audit files.

**Failure and continuation:** chapter-level — a failed chapter is
recorded and the next chapter runs; audit-level — an audit failure is a
result, not an exception; SOP-level — the gate is computed from whatever
chapters have audit results, and missing chapters block publication;
batch-level — the run report lists every chapter's state, so a partial
run is resumable with `--resume`. Final status semantics: a chapter is
PASSED only when its audit passed; the SOP is publishable only when
every chapter passed and the aggregate ≥ 70.

## 9. Context-window strategy (1F.1)

Token estimate: ~4 characters per token. Input budget 4096 tokens,
context cushion 512 tokens (never fill the window to the brim), dynamic
output cap 2048 tokens for the real provider. If the prompt would exceed
the budget, the longest section bodies are truncated first (never the
chapter structure), the truncation is flagged in the generation report
(`truncated_to_fit_context`), and the audit still runs on the result —
truncation is visible, not silent.

## 10. Design answers 1A–1H

### 1A. SOP architecture and chapter plan

The SOP is five chapters in a fixed dependency order. CH-01 (scope,
definitions, emergency sequencing rule) is the foundation: every later
chapter depends on its definitions and its rule. CH-02 (identification
and triage) turns observations into a risk level. CH-03 (immediate
response and escalation) turns the risk level into timed action and is
the only chapter that names helplines. CH-04 (roles, communication,
documentation) fixes who does what and what is recorded. CH-05
(aftercare, review, improvement) closes the loop and keeps the SOP
current. Dependencies are one-directional (each chapter depends only on
earlier chapters), so a chapter can be regenerated without touching
later chapters except for the CH-01 → CH-03 rule check, which is
re-run at audit time.

### 1B. Static versus dynamic

**Static (canonical):** the manual PDFs, the JSON schema, the legal
citations (MHCA 2017), the helpline numbers, the approved templates.
Static content is versioned in the repo, hashed at ingest, and re-verified
against its authoritative source at each SOP review. **Dynamic:** the
generated chapter JSON, audit scores, checkpoints, run reports — all
derived, all regenerable, all stamped with the input hash they came
from. **Boundary:** nothing dynamic is ever cited as a source; nothing
static is ever edited by the pipeline. **Source of truth:** for structure
the manual; for law the Gazette; for helplines the official service
pages; for the JSON shape the schema appendix. **Versioning:** semantic
versioning on the manual (a step/number/rule change is a minor version;
a change to the emergency sequencing rule is a major version with
re-training). **Update process:** change the manual or corpus, rebuild,
re-run; stale checkpoints force regeneration. **Conflict handling:** if
a static source and a generated chapter disagree, the static source
wins and the chapter fails audit; if two static sources conflict, the
higher-authority, newer one wins and the conflict is logged.

### 1C. Agents and pipeline architecture

See §2 for the component table. Hand-offs are files, not function
calls across agents: ingest hands pages to parse; parse hands a
structured draft to generate; RAG hands evidence to generate; generate
hands chapter JSON to audit; audit hands scores to the gate. Model
choices: mock (deterministic template rendering) by default;
OpenAI-compatible chat completions when `SOP_LLM_API_KEY` is set
(temperature 0, JSON response format, 30 s timeout, 2 retries).
Deterministic control boundaries: everything except the provider call
is a pure function; the provider's output is validated against the
schema before it is accepted, so a bad model reply can never produce a
publishable chapter.

### 1D. RAG design

See §7. In short: four corpora (legal, public-health, institutional,
templates), page/section-level provenance on every result, metadata
filters (jurisdiction, superseded, citable-only), hybrid TF-IDF +
authority retrieval with reranking, top-k 5, citation validation,
conflict/outdated handling, abstention on no result, and prompt-injection
quarantine. Retrieval is used at generation (evidence) and audit
(evidence validation) — never to decide structure, never to write steps.

### 1E. Generation, audit and scoring contract

See §5. The rubric has 9 parameters totalling exactly 100, with
anchors, evidence requirements, 6 hard-fail gates and the publication
rule (all chapters pass AND aggregate ≥ 70).

### 1F. Context, checkpoint, regeneration, failure

See §9 (context window), §8 (checkpoint/resume, regeneration/re-audit,
failure and continuation).

### 1G. Command-line interface

See §6 and `python -m sop_pipeline --help`.

### 1H. Architecture decision record

See §11.

## 11. Architecture decision record (ADR)

### ADR-1. Author the SOP manual ourselves (no manual was provided)

- **Decision:** write the 5-chapter SOP and the JSON schema ourselves
  and generate the PDFs with reportlab, instead of hunting for a
  third-party manual.
- **Alternatives:** use a public SOP/manual found online; write the
  manual as Markdown and convert it.
- **Trade-off:** authoring costs effort and the content is ours, not an
  institution's — but a found manual would bring unverifiable claims,
  unknown licensing and content we do not control, and Markdown
  conversion would not exercise real PDF extraction.
- **Rationale:** the assessment says no manual is provided and the
  project must author one; owning the content lets us verify every
  citation and design the CH-01 → CH-03 contradiction check.

### ADR-2. Stdlib-only core (no langchain, no jsonschema, no numpy)

- **Decision:** implement TF-IDF, the schema validator, the state
  machine and the providers with the standard library only; third-party
  packages are limited to pypdf, reportlab, Flask and gunicorn.
- **Alternatives:** langchain + FAISS for RAG; `jsonschema` for
  validation; numpy for vectors.
- **Trade-off:** more hand-written code (~200 lines for TF-IDF and the
  validator) and no vector-database scale — but zero heavyweight
  dependencies, a clean-environment install in seconds, and every
  algorithm is inspectable by a reviewer.
- **Rationale:** the corpus is 13 documents; a vector DB would be
  theatre. Reviewability beats framework fashion for a 100-point
  assessment.

### ADR-3. Mock provider as the default, real provider behind an env key

- **Decision:** the mock provider (deterministic template rendering) is
  the default; the OpenAI-compatible provider runs only when
  `SOP_LLM_API_KEY` is set.
- **Alternatives:** real LLM only; mock only.
- **Trade-off:** the mock cannot show real model behaviour, and the real
  provider needs a key and money — but every reviewer can run the full
  pipeline offline with no credentials, and the real path is genuinely
  wired for when a key exists.
- **Rationale:** the assessment requires mock mode; making it the
  default keeps the project runnable by anyone, anywhere.

### ADR-4. The manual is the source of truth for structure; RAG only grounds claims

- **Decision:** chapter structure, steps and prohibitions come from the
  parsed manual text; RAG supplies only evidence entries.
- **Alternatives:** let the model (or retrieval) invent the chapter
  structure; let RAG write the SOP steps.
- **Trade-off:** the pipeline cannot "improve" a badly written manual —
  but a generated chapter can never drift from the authoritative manual,
  and the audit can check the output against the input.
- **Rationale:** in a safety-critical SOP, drift between the manual and
  its JSON form is a defect, not a feature.

### ADR-5. Audit failures are results, not exceptions

- **Decision:** `AuditAgent.audit` returns a result dict; it never
  raises on a failing chapter. The orchestrator catches per-chapter
  exceptions and continues.
- **Alternatives:** raise on first failure and stop the run.
- **Trade-off:** a run can end with a mix of passes and failures, which
  is more code to report — but it is exactly the behaviour the
  assessment's section 3 assumes (CH-02 fails, CH-03 contradicts,
  CH-04 times out, CH-05 static-fails, and the run still has a
  reportable state).
- **Rationale:** stopping at the first failure would hide the other
  chapters' state and make resume/continuation meaningless.

### ADR-6. Evidence relevance is an explicit keyword contract, not a similarity guess

- **Decision:** a corpus document carries curated `keywords`; it counts
  as evidence only when a keyword (or a meaningful number / section
  reference) appears in the chapter text.
- **Alternatives:** attach the top-k retrieved documents as evidence
  regardless of what the chapter says; use a similarity threshold.
- **Trade-off:** keywords are hand-authored and must be maintained when
  the corpus changes — but the evidence list is then exactly the sources
  the chapter actually uses, which is what an auditor checks.
- **Rationale:** early runs attached every retrieved document to every
  chapter (including helplines to chapters that never mention them),
  which is precisely the kind of loose grounding the audit is meant to
  catch. The keyword contract fixed it and is itself tested.

### ADR-7. Checkpoints are per-chapter JSON files, not a database

- **Decision:** one JSON file per chapter in `checkpoints/`, with state
  and SHA-256 hashes; no SQLite, no server.
- **Alternatives:** SQLite database; a single run-state file.
- **Trade-off:** files are inspectable with any text editor and trivially
  deletable to force a re-run, but there is no transactional guarantee
  across chapters — acceptable, because each chapter's checkpoint is
  independent and a partial write is treated as absent (corrupt JSON →
  regenerate).
- **Rationale:** the assessment's resume story is per-chapter; files
  match that granularity and keep the project dependency-free.

### ADR-8. Run history as one JSON file per run, not a database

- **Decision:** every pipeline run appends one JSON record to `runs/`,
  the same file-per-record pattern as the checkpoints (ADR-7).
- **Alternatives:** SQLite; append to a single JSONL log; no run
  history at all (Section 3D as prose only).
- **Trade-off:** records are plain files an operator can read, grep and
  delete, and `metrics`/`compare` are pure functions over a list of
  dicts — but there is no query language and a very large history would
  need pruning (not a problem at assessment scale).
- **Rationale:** Section 3D asks for metrics "across 100 SOP runs" —
  prose cannot answer that; a database would add a dependency and a
  schema for data that is only ever read in full. Files match the
  project's dependency-free, inspectable style.

### ADR-9. The fault demo reuses the test scenarios, not a parallel implementation

- **Decision:** `faults.py` runs the same fault code paths as
  `tests/test_faults.py` (same provider fault, same audit calls, same
  pipeline run in a temp folder) and reports expected/actual/passed.
- **Alternatives:** a separate demo implementation; demo only in the
  web UI with hard-coded outcomes.
- **Trade-off:** the demo cannot show a fault the tests do not cover —
  but it can never drift from what the tests prove, and a scenario that
  passes in the demo is guaranteed to pass in the suite.
- **Rationale:** a demo that says PASS while the test says FAIL would
  be worse than no demo. One implementation, two front-ends (CLI and
  web UI).

## 12. Testing

`python -m unittest discover -s tests` — 106 tests, all offline:
ingest/parse, RAG, generation/audit, scoring, checkpoints, CLI, web UI,
and all 13 fault-injection scenarios (`tests/test_faults.py`). New in
this upgrade: `tests/test_metrics.py` (run records, Section 3D
aggregation, compare, synthetic run records), `tests/test_validate.py`
(valid manual + broken-manifest variants), `tests/test_fault_demo.py`
(the 13 scenarios through `sop_pipeline.faults`), and
`tests/test_web_upgrades.py` (new API routes, downloads, evidence
provenance). Tests that run the pipeline or the web app use temp
folders (and `SOP_RUNS_DIR` in `tests/test_web.py`) so the suite never
writes into the project's `runs/` directory. See the README for the
list. Run the suite before any commit.

## 13. Web UI

`app.py` (Flask) wraps the same `Pipeline` class as the CLI. Routes:
`/` (dashboard), `/api/status`, `/api/run` (POST), `/api/chapter/<id>`,
`/api/evidence/<id>`, `/api/publication`, plus the upgrade routes:
`/api/runs`, `/api/runs/<id>`, `/api/metrics`, `/api/compare`,
`/api/faults`, `/api/fault` (POST), `/api/download/chapter/<id>`,
`/api/download/report`. Paths come from `SOP_*` env vars
(`SOP_RUNS_DIR` included) so tests can point the app at temp folders.
The dashboard template renders rubric score bars per parameter, evidence
with provenance (title, provision, URL, date — enriched from the corpus
front-matter in `app.py`), the 13-button fault demo, run history with
metrics/compare, and download buttons. Deploy: `render.yaml` (Render
free tier) + `Procfile` (gunicorn).

## 14. Manual validation design (`validate.py`)

`validate_manual(manual_dir, schema_path)` returns
`{"ok": bool, "checks": [{"name": str, "ok": bool, "detail": str}]}` —
20 checks for the current manual (manifest loads, chapters listed,
schema appendix listed, schema file exists + parses + declares the
required fields, and per chapter: PDF exists, PDF readable, page count
sane (1–20), printed id/title match the manifest, manifest hash
matches). It reads the printed chapter heading from page 1 with pypdf,
the same way `ingest` does, so a title mismatch that would break
generation is caught before generation starts. The CLI prints
`Manual validation: N/M checks passed` and exits 0 only when all pass.

## 15. CI and submission helper

`.github/workflows/ci.yml` (runs on push to any branch): checkout,
set up Python 3.12, install pinned requirements, rebuild the manual,
run the full test suite, run the full mock pipeline, run
`--mode validate`, and fail the build unless `publication.json` says
`publishable: true` — checked with a small Python snippet, not by
parsing text output. `scripts/make_submission_zip.sh` zips the repo
(excluding `.venv`, `out/`, `checkpoints/`, `runs/`, `.git`,
`__pycache__`), prints the full commit SHA when run inside a git
checkout (otherwise the repo commits page), and prints the GitHub
archive URL for form field 2.3.
