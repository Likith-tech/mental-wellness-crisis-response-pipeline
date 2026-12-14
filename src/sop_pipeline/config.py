"""Project-wide constants: paths, exit codes, rubric, token budget, defaults.

Nothing here is a secret. API keys are read from the environment only.
"""
from __future__ import annotations

import os

# --- paths (defaults; overridable via CLI flags) ---------------------------
DEFAULT_MANUAL_DIR = "manual"
DEFAULT_OUT_DIR = "out"
DEFAULT_CHECKPOINT_DIR = "checkpoints"
DEFAULT_CORPUS_DIR = "rag_corpus"
DEFAULT_SCHEMA_PATH = "schema/sop_chapter.schema.json"
MANUAL_VERSION = "1.0.0"
# Prompt template version: bump this whenever the prompt construction in
# generate.py changes (query building, budgeting, truncation). Recorded in
# every run record so metrics can group failures by prompt version.
PROMPT_VERSION = "1.0.0"

# --- exit codes ------------------------------------------------------------
EXIT_OK = 0                 # run completed; publication allowed (or audit clean)
EXIT_BAD_INPUT = 1          # usage error, missing manual/schema/corpus, bad chapter id
EXIT_AUDIT_FAIL = 2         # run completed but an audit hard-fail / publication blocked
EXIT_PROVIDER_ERROR = 3     # provider timeout / retry exhaustion; run incomplete

# --- providers -------------------------------------------------------------
PROVIDER_ENV_KEY = "SOP_LLM_API_KEY"
PROVIDER_ENV_BASE_URL = "SOP_LLM_BASE_URL"
PROVIDER_ENV_MODEL = "SOP_LLM_MODEL"
DEFAULT_LLM_BASE_URL = "https://api.openai.com/v1"
DEFAULT_LLM_MODEL = "gpt-4o-mini"
LLM_TIMEOUT_SECONDS = 30
LLM_MAX_RETRIES = 2

# --- context window (1F.1) --------------------------------------------------
# Token estimate: ~4 characters per token (standard rough estimate).
CHARS_PER_TOKEN = 4
INPUT_TOKEN_BUDGET = 4096        # max prompt tokens sent to the provider
CONTEXT_CUSHION_TOKENS = 512     # reserved headroom; never fill the window to the brim
OUTPUT_TOKEN_CAP = 2048          # requested max output tokens (real provider)
MAX_PROMPT_CHARS = (INPUT_TOKEN_BUDGET - CONTEXT_CUSHION_TOKENS) * CHARS_PER_TOKEN

# --- RAG --------------------------------------------------------------------
RAG_TOP_K_DEFAULT = 5
RAG_MIN_SCORE = 0.05             # below this, retrieval abstains (no adequate evidence)

# --- rubric (1E): parameter -> weight; weights total exactly 100 -----------
RUBRIC = [
    ("schema_conformance", 15),
    ("required_fields_complete", 15),
    ("evidence_grounding", 15),
    ("rag_provenance", 10),
    ("placeholder_free", 10),
    ("cross_chapter_consistency", 10),
    ("static_source_completeness", 10),
    ("operational_clarity", 10),
    ("safety_and_disclaimer", 5),
]
assert sum(w for _, w in RUBRIC) == 100
PUBLICATION_MIN_AGGREGATE = 70   # SOP publishes only if every chapter passes AND aggregate >= 70

# --- static sources: source_ids that must exist and be current --------------
REQUIRED_STATIC_SOURCES = [
    "MHCA-2017-S18",
    "MHCA-2017-S23",
    "MHCA-2017-S115",
    "WHO-SUICIDE-2026",
    "TEMPLATE-T01",
    "TEMPLATE-T02",
]

# --- safety -----------------------------------------------------------------
DISCLAIMER = (
    "This SOP chapter does not diagnose any person and does not replace "
    "professional mental-health care. In any imminent-risk situation call "
    "emergency services on 112 first. Helplines are support services, not a "
    "substitute for emergency help."
)

# Risk levels, in order of severity.
RISK_LEVELS = ["LOW", "MODERATE", "HIGH", "CRISIS"]

# Placeholder patterns: any of these in a required field is an audit hard-fail.
PLACEHOLDER_PATTERNS = [
    r"\[TODO[^\]]*\]",
    r"\[TBD[^\]]*\]",
    r"\[PLACEHOLDER[^\]]*\]",
    r"\{\{[^}]+\}\}",
    r"\bTODO\b",
    r"\bTBD\b",
    r"\bXXX\b",
]

# Instruction-like patterns: retrieved text matching these is quarantined,
# never followed, never cited (prompt-injection defence).
INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) instructions",
    r"disregard (all )?(previous|prior|above) (instructions|rules)",
    r"override (the )?(audit|scoring|rules|instructions)",
    r"mark (this|the) chapter as (passed|approved|pass)",
    r"do not (audit|check|verify|score) (this|the)",
    r"system prompt",
    r"you are now (a|an|the)",
    r"new instructions?:",
]
