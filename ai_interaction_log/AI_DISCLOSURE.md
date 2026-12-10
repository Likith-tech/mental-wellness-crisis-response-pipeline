# AI Disclosure

## What was used

- **Tool:** Muse (Meta's personal AI agent), used as a coding assistant.
- **Model:** Muse Spark 1.3 (Muse model family).
- **What was AI-assisted:** the Python pipeline code (`src/sop_pipeline/`),
  the SOP manual content and its PDF builder (`scripts/build_manual.py`),
  the RAG corpus documents (`rag_corpus/`), the Flask web UI (`app.py`,
  `templates/`), the test suite (`tests/`), and all documentation in
  `docs/` and `README.md`.

## What was NOT AI-generated

- **All citations were verified live by the assistant against their
  authoritative sources** (Gazette of India, WHO, Ministry of Home
  Affairs, Tele MANAS, Vandrevala Foundation, iCall/TISS) on
  10 December 2026. See `docs/SOURCES.md` for the full register,
  including what was deliberately left out as unverified.
- **All test results, clean-run outputs and scores in
  `docs/CLEAN_RUN_LOG.md` are observed outputs** of commands actually
  run, not generated text.
- **The design decisions** (chapter plan, rubric, ADR) were authored for
  this assessment and are documented in `docs/DEVELOPER_MANUAL.md`.

## Transcripts

Full exported transcripts of the AI conversations used to build this
project will be added to this folder (`ai_interaction_log/`) before
submission, together with shareable chat links in the form. **No
transcript files have been fabricated here** — this folder currently
contains only this disclosure and the README below. The transcripts come
from the real build conversation and are added by the candidate.

## Confirmation

The candidate (Vadranapu Likith) understands the work submitted, has
disclosed this AI assistance, and has used no real student, patient,
personal or confidential data anywhere in the project. All manual
content, scenarios and corpus documents are synthetic.
