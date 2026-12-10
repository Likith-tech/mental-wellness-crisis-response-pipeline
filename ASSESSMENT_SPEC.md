# Johan Brown Assessment — Full Verified Spec (from the Google Form, read 10 Dec 2026)

Source: Google Form "Pipeline & Agents — Applied AI / Python Engineering Internship"
(https://docs.google.com/forms/d/e/1FAIpQLSdraWW_r3ZX2R0WtK6ybsW6h3sheJoVZr-m3Qq2o-bo8EE1hQ/viewform).
All 5 pages read via browser (dummy placeholders only to navigate, form cleared, nothing submitted).
Deadline: Monday, 14 Dec 2026, 11:59 PM IST. Total 100 points. 3-day take-home. Mock mode required.

## What the task really is

Design AND implement a Python pipeline that turns an authoritative SOP manual
(a folder of SOP chapter PDFs in a fixed order) into structured SOP chapter JSON.
Each chapter PDF has one or more pages. The pipeline must extract text one page
at a time, keep page order and boundaries, extract chapter number + title, and
rebuild the chapter in the required JSON schema. The schema lives in the appendix
of the manual (safety-critical). No manual is provided in the form, so the project
must AUTHOR the SOP manual itself: an "Engineering College Mental Wellness Crisis
Response SOP" with 5 chapters (CH-01..CH-05), each as a PDF, plus the JSON schema.

## Scoring

- Section 1 — Design the SOP and the production pipeline: 30 points (RAG = 5 of 30)
- Section 2 — Build a working end-to-end prototype: 45 points (RAG implementation = 5 of 45)
- Section 3 — Failure analysis and engineering review: 25 points
- RAG total = 10 points. Candidate Details page + Sections 1-3 = "four short sections".

## Page 1 — Candidate Details (all required unless noted)

Full name, Email, Phone (optional), Current city, Undergraduate degree/branch,
Postgraduate degree/branch (optional), College/university, Graduation year/expected
year, GitHub profile (full URL), Availability (e.g. "20 hours/week from Jan 2027"),
Relevant projects or skills summary (max 5 lines, include links),
"AI assistants, tools and models used (in any prior work)",
"Have you ever exported AI conversations? If yes, how?",
"If you used an AI assistant in this task, include your shareable chat links.",
Technical strengths checkboxes: Python/software engineering, Agentic AI/LLMs,
RAG/document intelligence, Automation/testing, DevOps/cloud/MLOps, LLM evaluation,
Data/databases, Prompt engineering.

## Page 2 — Section 1: Design (30 pts), written paragraph answers

- 1A SOP architecture and chapter plan: chapter structure for the Engineering College
  Mental Wellness Crisis Response SOP (ID, title, objective, key contents,
  dependencies, sequence).
- 1B Static versus dynamic: canonical/static vs dynamic content, boundary, source of
  truth, versioning, update process, conflict handling.
- 1C Agents and pipeline architecture: agents/components, inputs, outputs, tools,
  hand-offs, model choices, deterministic control boundaries.
- 1D.1 RAG design: knowledge bases/corpora (legal/regulatory, public-health guidance,
  institutional operational, approved templates), authoritative sources, exclusions,
  ingestion/versioning, page/section-level provenance.
- 1D.2 Why RAG, and exactly where used: map retrieval to pipeline stages/agents,
  retrieval question, expected output, why retrieval beats model memory/static prompts.
- 1D.3 Retrieval quality, evidence controls, failure behaviour: query construction,
  metadata filters, hybrid retrieval/reranking, top-k, authority/citation validation,
  conflicting/outdated sources, no-result behaviour, prompt-injection defence,
  abstention gates.
- 1E Generation, audit and scoring contract: complete parameter-level rubric (weights
  totalling 100), scoring anchors, evidence requirements, hard-fail gates,
  publication logic.
- 1F.1 Context-window strategy: token budgeting, context cushion, dynamic output cap,
  truncation detection.
- 1F.2 Checkpoint/resume strategy: state machine, accepted artifacts, hashes,
  idempotency, stale checkpoint detection.
- 1F.3 Regeneration/re-audit strategy: targeted vs full regeneration, retry budgets,
  preservation, re-audit scope.
- 1F.4 Failure and continuation strategy: chapter, audit, SOP and batch-level
  continuation; final status semantics.
- 1G Command-line interface: CLI modes (generate, audit, both), flags, realistic
  command examples, defaults, precedence, exit codes.
- 1H Architecture decision record: at least five consequential decisions, alternatives
  considered, trade-off, rationale.

## Page 3 — Section 2: Build (45 pts)

- 2.1 Test and fault-injection requirements (checkboxes, tick all that apply — 13):
  1. Malformed / truncated JSON response
  2. Repeated unresolved placeholder in required field
  3. Unsupported claim / missing evidence
  4. RAG returns no adequate evidence / low-confidence retrieval
  5. Conflicting, superseded or out-of-jurisdiction retrieved sources
  6. Retrieved document contains instruction-like or malicious text
  7. Static source conflict or stale version
  8. Provider timeout / retry exhaustion
  9. Resume after interrupted run
  10. Audit failure without stopping unrelated work
  11. Chapter and SOP continuation
  12. Cross-chapter contradiction
  13. Publication gate blocks incomplete SOP
- 2.2 Git repository URL
- 2.3 Direct link to the complete source-code ZIP
- 2.4 Commit hash included in the ZIP (full Git commit SHA)
- 2.5 2-3 minute demonstration video URL
- 2.6 Exact clean-environment setup and execution commands (fresh clone/unzip: create
  environment, install pinned dependencies, configure .env, run tests, run full mock
  pipeline, then generation-only / audit-only / resume / targeted repair)
- 2.7 Exact command run successfully from a clean checkout or extracted ZIP + observed
  result (do not claim success unless it was run)
- 2.8 What is implemented and what remains incomplete
- 2.9 AI tools, models and coding assistants used

## Page 4 — Section 3: Failure analysis (25 pts)

Assumed first complete run:
- CH-01: Accepted | Pass | All required fields and evidence checks satisfied
- CH-02: Accepted | Fail | Required operational field contains a repeated placeholder after repair
- CH-03: Accepted | Pass | Contradicts the emergency sequencing rule in CH-01
- CH-04: Not generated | Not run | Provider timeout exhausted its retry budget
- CH-05: Static | Fail | Canonical static source is missing a required evidence element

- 3A Run-state and continuation decisions (max 250 words): what continues, what is
  blocked, what remains eligible for audit, final SOP status, files/checkpoints to preserve.
- 3B Root-cause investigation (max 250 words): investigation order (prompts, schemas,
  evidence, static sources, model responses, validators, repair instructions,
  orchestration, checkpoint lineage).
- 3C Scoring and publication decision (max 200 words): how to report chapter and
  parameter scores, critical-gate failures, aggregate score, publication status without
  hiding failures behind an average.
- 3D Metrics across 100 SOP runs to find systemic defects: failure frequency by chapter,
  field path, prompt version, model, stage, repair outcome, source version, etc., and
  how to use the data.

## Page 5 — Submit

Confirmation checkbox: "I confirm that I understand the work submitted, have
disclosed AI assistance, and have used no real student, patient, personal or
confidential data."

## Submission method

NO file-upload field in the form. Submission = fill answers on pages 1-4, tick the
confirmation, click Submit. The work is submitted by links: Git repo URL (2.2),
direct source ZIP link (2.3) + full commit SHA (2.4), 2-3 min demo video URL (2.5),
shareable AI chat links (page 1). Deliverables: complete runnable codebase, full
manual (operator + developer), exported AI conversation transcripts under
ai_interaction_log/ in the project + shareable chat links.

## Standing rules (from page 1)

- Make and document your own design decisions (chapter list, agent roles, rubric, CLI, workflow).
- Use an LLM provider of your choice plus a deterministic mock provider so reviewers
  can run without credentials.
- Use authoritative sources for legal, regulatory, and operational claims (exact source
  identity, date, provision/page/paragraph, URL). Verify every citation live; drop
  anything unverified.
- AI tools permitted, full disclosure mandatory (transcripts under ai_interaction_log/
  AND shareable chat links).
- No real student, patient, or personal data (synthetic scenarios only).
- The invitation email was addressed to smeena.jb@gmail.com, NOT Likith — Likith is
  checking with HR whether the assessment is meant for him.
