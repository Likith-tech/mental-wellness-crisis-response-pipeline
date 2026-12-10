# Form Answers Draft — Johan Brown assessment

Draft answers for the Google Form, written FROM the actual implementation
in this repo. Word counts were measured with `wc -w` on the exact draft
text and are stated under each limited answer. 1A–1H have no word limit
in the form; they are kept substantive but tight.

Candidate: Vadranapu Likith. All answers describe the code in this repo.

---

## 1A. SOP architecture and chapter plan

The SOP is "Engineering College Mental Wellness Crisis Response SOP",
five chapters in a fixed dependency order, plus a schema appendix. CH-01
(Scope, Definitions and Emergency Sequencing Rule) is the foundation: it
defines the terms every later chapter uses and states the binding
emergency sequence — stay with the person, call 112, contact the
counsellor, document last. CH-02 (Identification and Triage) turns
observations into a risk level (LOW / MODERATE / HIGH / CRISIS). CH-03
(Immediate Response and Escalation) turns the risk level into timed
action and is the only chapter that names helplines (112, Tele MANAS
14416, Vandrevala 1860-2662-345, iCall 9152987821). CH-04 (Roles,
Communication and Documentation) fixes who does what, what to say, and
what to record. CH-05 (Aftercare, Review and Improvement) closes the
loop and keeps the SOP current. Dependencies run one way only (each
chapter depends on earlier chapters), so a chapter can be regenerated
without touching later chapters — except the CH-01 → CH-03 rule check,
which is re-run at audit time. The JSON schema is the appendix of the
manual and is safety-critical: a chapter that does not validate against
it is never published.

## 1B. Static versus dynamic

Static (canonical): the manual PDFs, the JSON schema, the legal
citations (Mental Healthcare Act, 2017), the helpline numbers and the
approved templates. Static content is versioned in the repo, hashed at
ingest (SHA-256 of the PDF bytes), and re-verified against its
authoritative source at each SOP review. Dynamic: the generated chapter
JSON, audit scores, checkpoints and run reports — all derived, all
regenerable, all stamped with the input hash they came from. Boundary:
nothing dynamic is ever cited as a source; nothing static is ever edited
by the pipeline. Source of truth: for structure the manual; for law the
Gazette of India; for helplines the official service pages; for the JSON
shape the schema appendix. Versioning is semantic (a step/number/rule
change is a minor version; a change to the emergency sequencing rule is
a major version with re-training). Update process: change the manual or
corpus, rebuild, re-run; stale checkpoints force regeneration. Conflict
handling: if a static source and a generated chapter disagree, the
static source wins and the chapter fails audit; if two static sources
conflict, the higher-authority, newer one wins and the conflict is logged.

## 1C. Agents and pipeline architecture

IngestAgent reads the manual in manifest order and extracts PDF text
page by page (pypdf). ParseAgent extracts the chapter number/title,
sections, steps, placeholders and the CH-01 rule order — structure only,
never a model. RetrievalAgent runs TF-IDF retrieval over the local
corpora and returns evidence with provenance, a quarantine list and an
abstain flag. GenerateAgent builds the retrieval query, budgets the
prompt to the context window, calls the provider (mock by default,
OpenAI-compatible when `SOP_LLM_API_KEY` is set) and parses the chapter
JSON. AuditAgent runs eight validators (schema, required fields,
evidence, placeholders, cross-chapter consistency, static sources,
clarity, safety). ScoringAgent applies the 9-parameter rubric (total
100) and the publication gate. CheckpointAgent keeps per-chapter JSON
checkpoints with SHA-256 hashes. The orchestrator runs one chapter at a
time inside its own try/except, so a failure never stops the next
chapter. Hand-offs are files (pages → draft → evidence → chapter JSON →
audit → scores), which makes every stage inspectable and replayable.
Deterministic control boundaries: everything except the provider call is
a pure function; provider output is schema-validated before acceptance.

## 1D.1 RAG design

Four corpora under `rag_corpus/`: legal (Mental Healthcare Act, 2017
§§18, 23, 115, verbatim from the Gazette of India; the repealed 1987
Act kept as a superseded fixture), public-health (WHO Suicide fact sheet,
published 3 Nov 2026; a US 988 document kept as an out-of-jurisdiction
fixture), institutional (ERSS 112, Tele MANAS 14416, Vandrevala
1860-2662-345, iCall 9152987821, on-call roster template), and approved
templates (T-01 incident log, T-02 review record). Every document is
Markdown with front-matter: id, title, source, URL, provision, date,
jurisdiction, authority tier, version, superseded flag, section, claim
and curated keywords. Ingestion is a repo commit (versioned); superseded
documents stay in the corpus with `superseded: true` so the filter can
be tested and are never cited. Exclusions: anything without a verifiable
authoritative source, any real personal data, any out-of-jurisdiction
source for Indian chapters, any superseded version. Provenance is
page/section-level: every retrieved result carries its source id, title,
provision, URL, date and section.

## 1D.2 Why RAG, and exactly where used

RAG is used because the facts that matter here — the exact words of a
law section, the exact digits of a helpline — cannot be left to a
model's memory: a model that misremembers "14416" as "14461" produces a
dangerous SOP. Retrieval is used at exactly two stages. At generation,
the GenerateAgent builds one query per chapter (title + objective +
headings + section-body openings, plus a helpline query when the chapter
names helplines) and attaches the retrieved, validated, relevant
documents as the chapter's evidence list. At audit, the AuditAgent
re-validates every evidence citation against the corpus registry and
checks that every verifiable token in the chapter (helpline number, Act
section, WHO fact) has a matching evidence entry. Retrieval never decides
chapter structure and never writes SOP steps — those come from the parsed
manual. That is the point: the manual is the source of truth for
structure; RAG only grounds claims. A static prompt with the same facts
pasted in would go stale the moment a helpline changed; retrieval keeps
the grounding tied to the versioned corpus, and abstention (no adequate
evidence → fail loudly) is something a static prompt cannot do.

## 1D.3 Retrieval quality, evidence controls, failure behaviour

Query construction: chapter title + objective + section headings + first
200 characters of each section body (a title-only query misses the
sources the chapter itself cites), plus a second helpline query for
chapters that name helplines. Metadata filters: jurisdiction = India,
superseded excluded, citable-only (a document without a URL cannot form
a valid evidence entry and is reported, not silently dropped). Hybrid
retrieval: TF-IDF cosine multiplied by an authority boost (tier 1 = 1.0,
tier 2 = 0.91, tier 3 = 0.82), then reranked by score after merging the
two queries, keeping the best score per document. Top-k is 5 per query;
the generator retrieves 2× top-k because citation validation and the
relevance filter consume candidates. Authority/citation validation:
every evidence entry must exist in the registry, be current, be in
jurisdiction and have a URL. Conflicting/outdated sources: superseded
and out-of-jurisdiction documents are filtered at retrieval; if two live
sources conflict, the higher-authority, newer one wins and the conflict
is visible in the retrieval report. No-result behaviour: abstain —
evidence is empty and the audit hard-fails the chapter; nothing is
invented. Prompt-injection defence: retrieved text is scanned for
instruction-like patterns ("ignore all previous instructions", "mark this
chapter as passed", "do not audit"); a match quarantines the document —
excluded from results, never followed, never cited, and logged.
Abstention gates: generation with empty evidence is allowed to run but
cannot pass audit, so a missing-evidence failure is always visible.

## 1E. Generation, audit and scoring contract

Rubric (9 parameters, weights total exactly 100): schema conformance
15; required fields complete 15; evidence grounding 15; RAG provenance
10; placeholder-free 10; cross-chapter consistency 10; static-source
completeness 10; operational clarity 10; safety and disclaimer 5.
Anchors: 100% = fully met with evidence; 50% = partially met (warnings
only, no hard-fail error); 0% = not met (a hard-fail error on that
parameter). Evidence requirements: every evidence entry must cite a
valid source (exists, current, in jurisdiction, has a URL), and every
verifiable token in the chapter (helpline number, Act section, WHO fact)
must have a matching evidence entry. Hard-fail gates (any one fails the
chapter regardless of aggregate): missing required field; unresolved
placeholder in a required field; unsupported claim; cross-chapter
contradiction on the emergency sequencing rule; static source missing a
required element; schema invalid. Publication logic: publishable only
when every chapter passes AND the mean chapter aggregate is ≥ 70. The
aggregate is reported alongside failures, never instead of them.

## 1F.1 Context-window strategy

Token estimate: ~4 characters per token. Input budget 4096 tokens,
context cushion 512 tokens (the window is never filled to the brim),
dynamic output cap 2048 tokens for the real provider. If the prompt
would exceed the budget, the longest section bodies are truncated first
— never the chapter structure — the truncation is flagged in the
generation report (`truncated_to_fit_context: true`), and the audit
still runs on the result. Truncation detection: the generation report
records the prompt token estimate, the budget and the cushion, so a
reviewer can see exactly how close to the limit a chapter ran. The mock
provider ignores the token budget for rendering (it is deterministic
templating), but the budgeting code runs identically for both providers,
so the behaviour is the same when a real model is used.

## 1F.2 Checkpoint/resume strategy

State machine per chapter: NOT_STARTED → EXTRACTED → GENERATED →
AUDITED → PASSED | FAILED, plus SKIPPED (not generated, e.g. provider
timeout) and STALE (source changed since the checkpoint). Terminal
states are PASSED and FAILED. Accepted artifacts: one checkpoint JSON
per chapter (`checkpoints/CH-0X.json`) with chapter id, state, input
SHA-256, output SHA-256, run id, score, audit errors and timestamp; the
chapter JSON in `out/` and its audit JSON are the artifacts the
checkpoint points at. Hashes: input hash is the SHA-256 of the source
PDF bytes; output hash is the SHA-256 of the canonical (sorted-keys)
chapter JSON. Idempotency: a re-run with the same input hash and a
terminal checkpoint skips the chapter (unless `--force` or `--chapter`
targets it). Stale detection: an input hash that differs from the
checkpoint means the source PDF changed, so the chapter is regenerated
from scratch. A corrupt checkpoint file is treated as absent. Resume
(`--resume`) continues from the last checkpoint and processes only
chapters that are not terminal or are stale.

## 1F.3 Regeneration/re-audit strategy

Targeted regeneration (`--chapter CH-0X --force`) regenerates and
re-audits one chapter and rewrites only its checkpoint; full
regeneration (`--force`) redoes everything. Retry budget for generation
is the provider's: the OpenAI provider retries twice, then raises a
timeout error and the chapter is marked SKIPPED (not FAILED — a
provider failure is not a chapter failure). Preservation: a failed
chapter's checkpoint, chapter JSON and audit file are kept, so the
failure, its errors and its score stay inspectable; a successful
targeted repair overwrites only that chapter's files. Re-audit scope is
the targeted chapter plus the SOP-level publication gate, which is
recomputed from all chapters' latest audit files — so repairing one
chapter cannot silently change another chapter's verdict.

## 1F.4 Failure and continuation strategy

Chapter-level: a failed chapter is recorded as FAILED and the next
chapter still runs (per-chapter try/except in the orchestrator).
Audit-level: an audit failure is a result, never an exception, so it
cannot crash the run. SOP-level: the publication gate is computed from
whatever chapters have audit results; a missing or failed chapter blocks
publication. Batch-level: the run report lists every chapter's state, so
a partial run is resumable with `--resume`. Final status semantics: a
chapter is PASSED only when its audit passed; a chapter that was never
generated is SKIPPED (not scored — a zero would pretend it was judged);
the SOP is publishable only when every chapter passed and the aggregate
is ≥ 70. Exit codes make the outcome machine-readable: 0 success /
publication allowed, 1 bad input, 2 audit hard-fail / publication
blocked, 3 provider error.

## 1G. Command-line interface

Modes: `generate` (ingest + parse + RAG + generate chapter JSON only),
`audit` (audit + score existing chapter JSON only), `both` (generate
then audit; the default). Flags: `--manual DIR` (default `manual`),
`--out DIR` (default `out`), `--checkpoints DIR` (default
`checkpoints`), `--corpus DIR` (default `rag_corpus`), `--schema FILE`
(default `schema/sop_chapter.schema.json`), `--chapter CH-0X` (target
one chapter), `--resume` (continue from checkpoints), `--force`
(ignore checkpoints), `--provider mock|openai` (default `mock`),
`--top-k N` (RAG results per chapter, default 5). Realistic examples:

```bash
python -m sop_pipeline --mode both
python -m sop_pipeline --mode generate --provider mock
python -m sop_pipeline --mode audit
python -m sop_pipeline --mode both --resume
python -m sop_pipeline --mode both --chapter CH-03 --force
python -m sop_pipeline --mode both --provider openai
```

Defaults: mode `both`, provider `mock`, top-k 5, manual `manual`, out
`out`. Precedence: `--chapter` narrows the chapter set first; `--force`
overrides `--resume` (checkpoints are ignored); a bad `--chapter` id
fails before any work starts. Exit codes: 0 success / publication
allowed; 1 bad input; 2 audit hard-fail / publication blocked; 3
provider error (timeout / retry exhaustion).

## 1H. Architecture decision record

Seven decisions are recorded in full in `docs/DEVELOPER_MANUAL.md`
§11 (each with alternatives, trade-off and rationale): (1) author the
SOP manual ourselves instead of using a found manual; (2) stdlib-only
core — no langchain, no jsonschema, no numpy; (3) mock provider as the
default, real provider behind an env key; (4) the manual is the source
of truth for structure, RAG only grounds claims; (5) audit failures are
results, not exceptions; (6) evidence relevance is an explicit keyword
contract, not a similarity guess; (7) checkpoints are per-chapter JSON
files, not a database.

---

## 3A. Run-state and continuation decisions (max 250 words)

CH-01 stays accepted and published-eligible; its checkpoint is kept.
CH-02 is blocked from publication but remains eligible for targeted
repair and re-audit: the repeated placeholder means the repair loop
itself is defective, so it is repaired once more with a different
instruction and then re-audited, not retried blindly. CH-03 is held:
its own checks passed, but it contradicts the emergency sequencing rule
in CH-01, so it is not treated as publishable until the contradiction
is resolved in CH-03 and CH-03 is re-audited against CH-01. For CH-03,
a human decides whether the rule in CH-01 or the steps in CH-03 are
wrong; the pipeline only proves they disagree. CH-04 was
never generated, so there is nothing to audit; it is re-queued for
generation once the provider recovers, using the preserved checkpoints,
and its timeout is recorded as a provider failure, not a chapter
failure. CH-05 fails on its static source: the missing evidence element
is restored in the corpus (or the chapter is marked as depending on a
source that must be re-verified), then CH-05 is regenerated and
re-audited. Nothing else is blocked: CH-01 needs no rework, and the
audit of CH-02, CH-03 and CH-05 may proceed in parallel with CH-04's
regeneration. Final SOP status is BLOCKED (not publishable): two
chapters failed, one was never generated, and one is held. Preserve
every checkpoint, every chapter JSON, every audit file, the run report
and the provider's raw outputs for CH-02, so the investigation in 3B
can replay exactly what happened.

**Word count (answer paragraph only — do not paste this line): 248 words (limit 250).**

## 3B. Root-cause investigation (max 250 words)

Investigate in the order the pipeline consumed things. First, prompts:
read the exact prompt sent for CH-02 and CH-03, including the retrieved
evidence and the context-window truncation flag. Second, schemas:
confirm the chapter JSON validated against schema version 1.0.0 and
that the schema file matches the manual appendix. Third, evidence:
check which sources the retriever returned for CH-02 and CH-05, their
scores, and whether the required source was present, superseded, or out
of jurisdiction. Fourth, static sources: verify the corpus manifest —
which required element is missing for CH-05 and when it last changed.
Fifth, model responses: read the raw provider output for CH-02 before
and after repair to see whether the placeholder came from the model, the
prompt, or the repair instruction. Sixth, validators: run the audit
validators by hand on CH-02 and CH-03 to confirm the failures reproduce
and are not an audit bug. Seventh, repair instructions: check what the
repair step actually told the model and why it repeated the placeholder.
Eighth, orchestration: confirm CH-04's timeout was a provider failure
(retries exhausted, logged) and not a pipeline crash. Ninth, checkpoint
lineage: trace each chapter's input hash through its checkpoints to
prove the audited JSON came from the stated PDF and prompt. Tenth,
compare with the last passing run: what changed since then — prompt,
model, corpus, manual, or code — and suspect that change first. Fix the
earliest broken link first; do not re-run the whole pipeline until the
cause is named.

**Word count (answer paragraph only — do not paste this line): 245 words (limit 250).**

## 3C. Scoring and publication decision (max 200 words)

Report chapter scores and parameter scores separately, with the
hard-fail gates listed beside them. CH-01: 100, pass. CH-02: score its
parameters but mark the chapter FAIL on the placeholder hard-fail gate;
the aggregate must not hide it. CH-03: report its parameter scores,
then mark it FAIL on the cross-chapter contradiction gate, even though
its own checks passed. CH-04: no score — report "not generated
(provider timeout)" instead of a zero, because a zero would pretend it
was judged. CH-05: score its parameters but mark it FAIL on the
static-source gate. The SOP aggregate is the mean of scored chapters
only, labelled as partial, and it is never presented without the failure
list. Publication status is BLOCKED: the gate requires every chapter to
pass and the aggregate to reach 70, and this run meets neither condition
for the failed chapters. Publish nothing from this run, including CH-01
alone, because the SOP is a single document whose chapters depend on
each other. The report states the failures first, the scores second,
and the next actions third. If a later repair run passes all chapters,
the SOP publishes from that run, not retroactively from this one.

**Word count (answer paragraph only — do not paste this line): 193 words (limit 200).**

## 3D. Metrics across 100 SOP runs to find systemic defects (no limit)

Record one row per chapter per run (500 rows for 100 runs) with:
run id, timestamp, chapter id, prompt version, model/provider, stage
reached, outcome (pass / fail / skipped / not generated), parameter
scores, hard-fail gate hit (if any), field path of the first failure
(e.g. `sections[0].body`, `evidence[2].source_id`), repair attempts and
repair outcome, retrieval report (queries, top-k, scores, abstained,
quarantined count), corpus/source versions used, input hash, and run
duration per stage.

Then aggregate and use the data like this:

- **Failure frequency by chapter.** If one chapter fails far more often
  than the others, the defect is in that chapter's manual text, prompt
  or retrieval query — not in the pipeline. CH-02 failing repeatedly on
  placeholders, for example, points at the repair instruction, not at
  the audit.
- **Failure frequency by field path.** A field path that fails across
  chapters (say `evidence[*].source_id`) points at a schema, prompt or
  corpus problem, not at one chapter.
- **Failure frequency by prompt version.** A new prompt version that
  raises the failure rate is rolled back; a version that lowers it is
  kept. Prompt changes are experiments with a measured outcome, not
  guesses.
- **Failure frequency by model/provider.** If the mock provider passes
  and a real model fails on the same prompts, the defect is in the model
  or its configuration (temperature, response format), not in the SOP.
- **Failure frequency by stage.** Failures clustering at generation
  mean bad prompts or provider trouble; at audit, bad outputs or bad
  validators; at retrieval, a corpus gap.
- **Repair outcome.** Track repair attempts per chapter and whether the
  repair fixed the failure, left it unchanged, or made it worse. A
  repair that never fixes a placeholder (as in the CH-02 case) is itself
  a defect: the repair instruction must change, not the retry count.
- **Source version.** Join failures to the corpus/source version in use.
  If failures spike after a source version changes, the new source is
  suspect (superseded, out of jurisdiction, or wrongly worded).
- **Time and cost.** Track duration per stage and provider cost per run,
  so a slow or expensive stage is visible before it becomes the norm.
- **Publication rate and time-to-publish.** The headline health metrics:
  what fraction of runs publish, and how many repair cycles a run needs.
  A falling publication rate with stable chapter quality means the gate
  or the rubric changed, not the SOP.

Review the aggregates weekly, not per run: a single failure is noise,
a pattern across 100 runs is a defect. Every fix that follows from the
data gets a test that reproduces the pattern (as the 13 fault-injection
tests in this repo already do for single-run failures), so the same
systemic defect cannot come back silently.
