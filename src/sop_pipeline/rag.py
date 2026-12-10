"""RAG: local deterministic retrieval over authored corpora.

Corpora (rag_corpus/):
  legal/         Mental Healthcare Act, 2017 (India) — verified sections
  public_health/ WHO guidance — verified fact sheet
  institutional/ college operational documents (templates, roster)
  templates/     approved incident-log and review templates

Each corpus document is Markdown with a YAML-style front-matter block
(id, title, source, url, provision, date, jurisdiction, authority_tier,
version, superseded, section, claim). Retrieval is TF-IDF (stdlib only)
with an authority boost, metadata filters, and a rerank. Every result
carries page/section-level provenance. Retrieved text matching an
instruction-like pattern is quarantined: excluded from results, never
followed, never cited, and logged as an audit event.

No-result behaviour: if no document scores above RAG_MIN_SCORE, retrieval
ABSTAINS (empty results, abstained=True). The generator must then mark the
claim unsupported; it must never invent evidence.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from .config import INJECTION_PATTERNS, RAG_MIN_SCORE

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with",
    "is", "are", "was", "were", "be", "by", "at", "as", "it", "its", "this",
    "that", "from", "not", "no", "do", "does", "did", "can", "will", "shall",
    "should", "must", "may", "who", "what", "when", "where", "how", "if",
    "then", "than", "so", "such", "into", "about", "after", "before", "per",
    "under", "over", "between", "each", "any", "all", "also", "one", "two",
}

INJECTION_RES = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]

# Authority tiers: 1 = primary law / official guidance, 2 = official
# operational documents, 3 = approved internal templates.
TIER_BOOST = {1: 1.0, 2: 0.7, 3: 0.4}


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if t not in STOPWORDS and len(t) > 1]


def parse_front_matter(text: str) -> tuple[dict, str]:
    """Parse a leading --- YAML-style block. Returns (metadata, body)."""
    meta: dict = {}
    body = text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            block = text[3:end].strip()
            body = text[end + 4:].strip()
            for line in block.splitlines():
                if ":" in line:
                    key, _, value = line.partition(":")
                    value = value.strip().strip('"').strip("'")
                    if value.lower() in ("true", "false"):
                        value = value.lower() == "true"
                    elif value.isdigit():
                        value = int(value)
                    meta[key.strip()] = value
    return meta, body


def scan_injection(text: str) -> list[str]:
    """Return the injection patterns matched in the text (empty = clean)."""
    return [rx.pattern for rx in INJECTION_RES if rx.search(text)]


class CorpusDocument:
    def __init__(self, meta: dict, body: str, path: Path):
        self.id: str = str(meta.get("id", path.stem))
        self.title: str = str(meta.get("title", self.id))
        self.source: str = str(meta.get("source", ""))
        self.url: str = str(meta.get("url", ""))
        self.provision: str = str(meta.get("provision", ""))
        self.date: str = str(meta.get("date", ""))
        self.jurisdiction: str = str(meta.get("jurisdiction", ""))
        self.authority_tier: int = int(meta.get("authority_tier", 3))
        self.version: str = str(meta.get("version", ""))
        self.superseded: bool = bool(meta.get("superseded", False))
        self.section: str = str(meta.get("section", ""))
        self.claim: str = str(meta.get("claim", ""))
        self.keywords: list[str] = [
            k.strip().lower()
            for k in str(meta.get("keywords", "")).split(", ")
            if k.strip()
        ]
        self.body: str = body
        self.path: Path = path

    def text_for_index(self) -> str:
        return f"{self.title} {self.section} {self.claim} {self.body}"

    def provenance(self) -> dict:
        return {
            "source_id": self.id,
            "title": self.title,
            "source": self.source,
            "provision": self.provision,
            "url": self.url,
            "date": self.date,
            "section": self.section,
            "jurisdiction": self.jurisdiction,
        }


class Corpus:
    """All corpus documents, with a TF-IDF index built once at load."""

    def __init__(self, docs: list[CorpusDocument]):
        self.docs = docs
        self.by_id = {d.id: d for d in docs}
        self._build_index()

    @classmethod
    def load(cls, corpus_dir: str | Path) -> "Corpus":
        corpus_dir = Path(corpus_dir)
        if not corpus_dir.is_dir():
            raise FileNotFoundError(f"corpus directory not found: {corpus_dir}")
        docs: list[CorpusDocument] = []
        for path in sorted(corpus_dir.rglob("*.md")):
            meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
            docs.append(CorpusDocument(meta, body, path))
        if not docs:
            raise FileNotFoundError(f"no corpus documents in {corpus_dir}")
        return cls(docs)

    def _build_index(self) -> None:
        self._df: dict[str, int] = {}
        self._vectors: list[dict[str, float]] = []
        token_lists = [tokenize(d.text_for_index()) for d in self.docs]
        for tokens in token_lists:
            for term in set(tokens):
                self._df[term] = self._df.get(term, 0) + 1
        n = max(len(self.docs), 1)
        self._idf = {t: math.log((n + 1) / (df + 1)) + 1.0
                     for t, df in self._df.items()}
        for tokens in token_lists:
            vec: dict[str, float] = {}
            for term in tokens:
                vec[term] = vec.get(term, 0.0) + 1.0
            length = len(tokens) or 1
            vec = {t: (c / length) * self._idf.get(t, 1.0)
                   for t, c in vec.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self._vectors.append({t: v / norm for t, v in vec.items()})

    def _cosine(self, query_vec: dict[str, float], doc_vec: dict[str, float]) -> float:
        return sum(q * doc_vec.get(t, 0.0) for t, q in query_vec.items())

    def retrieve(self, query: str, top_k: int = 5,
                 jurisdiction: str = "India",
                 include_superseded: bool = False,
                 citable_only: bool = True) -> dict:
        """Hybrid retrieval: TF-IDF cosine + authority-tier boost, reranked.

        Metadata filters: jurisdiction must match (default India) and
        superseded documents are excluded unless explicitly requested.
        With citable_only (default), documents without a source URL are
        excluded from results — they cannot form a valid evidence entry
        (the schema requires a URL) — and are reported in
        excluded_uncitable so the exclusion is visible, not silent.
        Returns {"results": [...], "quarantined": [...],
                 "excluded_uncitable": [...], "abstained": bool}.
        A result: {"doc": CorpusDocument, "score": float, "snippet": str}.
        """
        query_tokens = tokenize(query)
        qvec: dict[str, float] = {}
        for term in query_tokens:
            qvec[term] = qvec.get(term, 0.0) + 1.0
        qnorm = math.sqrt(sum(v * v for v in qvec.values())) or 1.0
        qvec = {t: (v / qnorm) * self._idf.get(t, 1.0) for t, v in qvec.items()}

        scored = []
        quarantined = []
        excluded_uncitable = []
        for doc, dvec in zip(self.docs, self._vectors):
            if jurisdiction and doc.jurisdiction and doc.jurisdiction != jurisdiction:
                continue  # out-of-jurisdiction: filtered out, never cited
            if doc.superseded and not include_superseded:
                continue  # superseded: excluded from current citations
            if citable_only and not doc.url:
                excluded_uncitable.append({
                    "source_id": doc.id,
                    "reason": "no source URL; cannot be cited as evidence",
                })
                continue
            hits = scan_injection(doc.body)
            if hits:
                quarantined.append({
                    "source_id": doc.id, "patterns": hits,
                    "action": "quarantined — excluded from results, never followed",
                })
                continue
            cosine = self._cosine(qvec, dvec)
            # Authority is a multiplier on textual similarity, never a
            # floor: a document sharing no query terms scores 0, so a
            # query with no adequate evidence abstains instead of
            # returning an irrelevant "authoritative" document.
            hybrid = cosine * (0.7 + 0.3 * TIER_BOOST.get(doc.authority_tier, 0.4))
            scored.append((hybrid, doc))
        scored.sort(key=lambda item: item[0], reverse=True)

        results = []
        for score, doc in scored[:top_k]:
            if score < RAG_MIN_SCORE:
                continue
            snippet = doc.claim or doc.body[:240].replace("\n", " ")
            results.append({"doc": doc, "score": round(score, 4),
                            "snippet": snippet})
        return {
            "results": results,
            "quarantined": quarantined,
            "excluded_uncitable": excluded_uncitable,
            "abstained": len(results) == 0,
        }


def validate_citation(source_id: str, corpus: Corpus,
                      jurisdiction: str = "India") -> tuple[bool, str]:
    """Check a citation is usable: exists, current, in jurisdiction, has a URL."""
    doc = corpus.by_id.get(source_id)
    if doc is None:
        return False, f"unknown source_id {source_id!r} (not in corpus registry)"
    if doc.superseded:
        return False, f"{source_id} is superseded and must not be cited as current"
    if jurisdiction and doc.jurisdiction and doc.jurisdiction != jurisdiction:
        return False, f"{source_id} is out of jurisdiction ({doc.jurisdiction})"
    if not doc.url:
        return False, f"{source_id} has no source URL"
    return True, "ok"
