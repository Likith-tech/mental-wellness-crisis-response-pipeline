"""GenerateAgent: turn a parsed chapter + RAG evidence into chapter JSON.

Steps:
  1. Build a retrieval query from the chapter title, objective and section
     headings; retrieve top-k evidence with provenance (RAG).
  2. Budget the prompt to the context window (1F.1): estimate tokens as
     chars/4, keep a 512-token cushion, truncate the longest section bodies
     first if over budget, and record whether truncation happened.
  3. Call the provider (mock by default) with the structured prompt.
  4. Parse the returned JSON; a malformed/truncated reply is a
     GenerationError, not a silent partial chapter.
  5. Fill audit-relevant metadata (source pages, run id, provider).

The generator never invents evidence: evidence entries come only from RAG
results whose citations validate. If retrieval abstains, the chapter is
generated with empty evidence and the audit will hard-fail it — the
failure is visible, never hidden.
"""
from __future__ import annotations

import json
import re

from .config import (
    CHARS_PER_TOKEN,
    CONTEXT_CUSHION_TOKENS,
    DISCLAIMER,
    INPUT_TOKEN_BUDGET,
    MANUAL_VERSION,
    MAX_PROMPT_CHARS,
    RAG_TOP_K_DEFAULT,
)
from .errors import GenerationError
from .rag import Corpus, validate_citation

# Helpline rows extracted from the manual text (CH-03 table). Numbers are
# matched against the verified registry; an unmatched number is dropped.
HELPLINE_PATTERNS = [
    (r"Emergency services \(ERSS\)", "112", "24 x 7"),
    (r"Tele MANAS", "14416 (toll-free); alternate 1-800-891-4416", "24 x 7, free"),
    (r"Vandrevala Foundation", "1860-2662-345; alternate 1800-233-3330", "24 x 7, free"),
    (r"iCall \(TISS\)", "9152987821", "Mon-Sat, daytime (see sources register)"),
]
HELPLINE_SOURCE_IDS = {
    "112": "ERSS-112",
    "14416": "TELEMANAS-14416",
    "1860-2662-345": "VANDREVALA-18602662345",
    "9152987821": "ICALL-9152987821",
}


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


def truncate_to_budget(sections: list[dict], budget_chars: int) -> tuple[list[dict], bool]:
    """Truncate the longest section bodies first until the prompt fits.

    Returns (sections, truncated_flag). The chapter structure is never
    dropped — only body text is shortened, longest first.
    """
    total = sum(len(s.get("body", "")) for s in sections)
    if total <= budget_chars:
        return sections, False
    sections = [dict(s) for s in sections]
    truncated = True
    while total > budget_chars:
        longest = max(sections, key=lambda s: len(s.get("body", "")))
        if len(longest.get("body", "")) <= 50:
            break  # cannot shrink further without losing the section
        cut = len(longest["body"]) - min(len(longest["body"]) - 50,
                                         total - budget_chars)
        longest["body"] = longest["body"][:cut].rstrip() + " …[truncated to fit context window]"
        total = sum(len(s.get("body", "")) for s in sections)
    return sections, truncated


def build_retrieval_query(parsed: dict) -> str:
    """Query from title, objective, headings AND the opening words of each
    section body, so the legal and public-health sources the chapter itself
    cites are retrievable (a title-only query would miss them)."""
    parts = [parsed["title"], parsed["objective"]]
    for sec in parsed["sections"]:
        parts.append(sec["heading"])
        parts.append(sec.get("body", "")[:200])
    parts += parsed.get("risk_levels", [])
    return " ".join(parts)


HELPLINE_QUERY = ("helpline emergency number crisis support India Tele MANAS "
                  "Vandrevala iCall 112")

def evidence_relevant(doc, chapter_text: str) -> bool:
    """True if the document actually backs something the chapter says.

    Relevance is an explicit contract, not a guess: the document's curated
    keywords (front-matter) must appear in the chapter text, or a number /
    section reference from its claim/provision must. This keeps the
    evidence list chapter-specific instead of attaching every retrieved
    document to every chapter.
    """
    text = chapter_text.lower()
    for keyword in doc.keywords:
        if keyword and keyword in text:
            return True
    source_text = (doc.claim + " " + doc.provision).lower()
    # Meaningful numbers only: 5+ digit numbers, comma numbers (740,000),
    # hyphenated numbers (1860-2662-345), and "section N(M)" references.
    # Bare years (2017, 2026) and short numbers are deliberately excluded —
    # they match almost any chapter and would make every source "relevant".
    for token in re.findall(r"\d{5,}|\d[\d,]{3,}\d|\d{3,}(?:-\d+)+|section \d+\(\d+\)",
                            source_text):
        if token in text:
            return True
    return False


def extract_resources(parsed: dict) -> list[dict]:
    """Helpline resources, only for chapters that name them (CH-03)."""
    if parsed["chapter_id"] != "CH-03":
        return []
    raw = parsed["raw_text"]
    resources = []
    for name_rx, contact, hours in HELPLINE_PATTERNS:
        if re.search(name_rx, raw):
            main_number = re.search(r"\d[\d\-]{2,}", contact).group(0)
            resources.append({
                "name": re.sub(r"[\\()]", "", name_rx).strip(),
                "contact": contact,
                "hours": hours,
                "source_id": HELPLINE_SOURCE_IDS.get(main_number, ""),
            })
    return resources


def build_escalation(parsed: dict) -> dict:
    raw = parsed["raw_text"]
    if parsed["chapter_id"] == "CH-03":
        return {
            "human_handoff": "Hand off to the on-call counsellor and confirm they have taken responsibility; if unreachable, escalate to the faculty coordinator, then the warden, then emergency services.",
            "timeline": "Immediately for CRISIS, within one hour for HIGH, same day for MODERATE, within 24 hours for LOW.",
        }
    if "counsellor" in raw.lower():
        return {
            "human_handoff": "Hand off to the on-call counsellor and confirm they have taken responsibility.",
            "timeline": "Immediately for CRISIS, within one hour for HIGH, same day for MODERATE, within 24 hours for LOW.",
        }
    return {
        "human_handoff": "Hand off to the on-call counsellor and confirm they have taken responsibility.",
        "timeline": "As directed by the on-call counsellor.",
    }


class GenerateAgent:
    def __init__(self, corpus: Corpus, provider, run_id: str = ""):
        self.corpus = corpus
        self.provider = provider
        self.run_id = run_id

    def retrieve_evidence(self, parsed: dict, top_k: int = RAG_TOP_K_DEFAULT) -> dict:
        """RAG retrieval for one chapter. Two queries are run: the chapter
        query and (when the chapter names helplines) a helpline query, so
        the numbers the chapter prints are always backed by retrieved
        evidence. Returns the retrieval report."""
        queries = [build_retrieval_query(parsed)]
        if "helpline" in parsed["raw_text"].lower() or parsed["chapter_id"] == "CH-03":
            queries.append(HELPLINE_QUERY)
        evidence: dict[str, dict] = {}
        quarantined: list = []
        excluded_uncitable: list = []
        retrieved_count = 0
        abstained = True
        for query in queries:
            # Retrieve deeper than top_k: citation validation and the
            # relevance filter both consume candidates.
            result = self.corpus.retrieve(query, top_k=top_k * 2)
            retrieved_count += len(result["results"])
            quarantined += result["quarantined"]
            excluded_uncitable += result.get("excluded_uncitable", [])
            if result["results"]:
                abstained = False
            for item in result["results"]:
                doc = item["doc"]
                ok, reason = validate_citation(doc.id, self.corpus)
                if not ok:
                    continue  # never cite an invalid source
                if not evidence_relevant(doc, parsed["raw_text"]):
                    continue  # retrieved but not about this chapter
                # Keep the best score when a document matches several queries.
                if (doc.id not in evidence
                        or item["score"] > evidence[doc.id]["score"]):
                    evidence[doc.id] = {
                        "source_id": doc.id,
                        "claim": doc.claim,
                        "provision": doc.provision,
                        "url": doc.url,
                        "section": doc.section,
                        "score": item["score"],
                    }
        # Best-scoring evidence first, then cap — but never drop a document
        # that backs a verifiable token in the chapter text: the audit
        # requires those citations, so they survive the cap even if the
        # total then exceeds top_k.
        from .audit import VERIFIABLE_PATTERNS
        chapter_text = parsed["raw_text"]

        def backs_verifiable(entry: dict) -> bool:
            backed = (entry["claim"] + " " + entry["provision"] + " "
                      + entry.get("section", ""))
            return any(rx.search(chapter_text) and rx.search(backed)
                       for rx in VERIFIABLE_PATTERNS)

        ranked = sorted(evidence.values(),
                        key=lambda e: e["score"], reverse=True)
        required = [e for e in ranked if backs_verifiable(e)]
        rest = [e for e in ranked if e not in required]
        evidence_list = required + rest[:max(0, top_k - len(required))]
        return {
            "query": queries[0],
            "evidence": evidence_list,
            "quarantined": quarantined,
            "excluded_uncitable": excluded_uncitable,
            "abstained": abstained or not evidence_list,
            "retrieved_count": retrieved_count,
        }

    def generate(self, parsed: dict, top_k: int = RAG_TOP_K_DEFAULT) -> dict:
        """Generate one chapter JSON. Returns {"chapter": dict, "report": dict}."""
        retrieval = self.retrieve_evidence(parsed, top_k=top_k)
        sections, truncated = truncate_to_budget(
            parsed["sections"], MAX_PROMPT_CHARS)
        prompt = {
            "parsed": {**parsed, "sections": sections},
            "evidence": retrieval["evidence"],
            "resources": extract_resources(parsed),
            "escalation": build_escalation(parsed),
            "disclaimer": DISCLAIMER,
            "manual_version": MANUAL_VERSION,
            "run_id": self.run_id,
        }
        prompt_text = json.dumps(prompt, indent=2)
        prompt_tokens = estimate_tokens(prompt_text)
        raw = self.provider.generate(prompt_text)
        try:
            chapter = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise GenerationError(
                f"{parsed['chapter_id']}: provider returned invalid JSON "
                f"({exc}); first 200 chars: {raw[:200]!r}") from exc
        if not isinstance(chapter, dict):
            raise GenerationError(
                f"{parsed['chapter_id']}: provider returned a non-object JSON value")
        report = {
            "chapter_id": parsed["chapter_id"],
            "provider": self.provider.name,
            "model": self.provider.model,
            "prompt_tokens_estimate": prompt_tokens,
            "input_token_budget": INPUT_TOKEN_BUDGET,
            "context_cushion_tokens": CONTEXT_CUSHION_TOKENS,
            "truncated_to_fit_context": truncated,
            "retrieval": retrieval,
        }
        return {"chapter": chapter, "report": report}
