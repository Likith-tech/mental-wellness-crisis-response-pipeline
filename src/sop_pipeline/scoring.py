"""Scoring: parameter-level rubric (weights total exactly 100), anchors,
hard-fail gates and the publication gate.

Rubric (weight):
  schema_conformance            15
  required_fields_complete      15
  evidence_grounding            15
  rag_provenance                10
  placeholder_free              10
  cross_chapter_consistency     10
  static_source_completeness    10
  operational_clarity           10
  safety_and_disclaimer          5
  TOTAL                        100

Anchors: 100% = fully met; 50% = partially met (warnings only, no errors);
0% = not met (an error on that parameter). A chapter with any hard-fail
error scores FAIL regardless of its aggregate: the aggregate is reported
alongside the failure, never instead of it. The SOP publishes only when
every chapter passes AND the mean chapter aggregate is >= 70.
"""
from __future__ import annotations

from .config import PUBLICATION_MIN_AGGREGATE, RUBRIC

ANCHORS = {
    "full": "100%: the parameter is fully met, with evidence.",
    "partial": "50%: partially met — warnings only, no hard-fail error.",
    "none": "0%: not met — a hard-fail error on this parameter.",
}


def score_chapter(audit: dict, retrieval_report: dict | None = None) -> dict:
    """Score one audited chapter. Returns parameter scores + aggregate."""
    checks = audit.get("checks", {})
    errors = audit.get("errors", [])
    warnings = audit.get("warnings", [])

    def param_score(key: str, warning_key: str | None = None) -> float:
        if checks.get(key) is False:
            return 0.0
        if warning_key and any(warning_key in w for w in warnings):
            return 50.0
        return 100.0

    params: dict[str, dict] = {}
    params["schema_conformance"] = {
        "score": param_score("schema_conformance"), "weight": 15}
    params["required_fields_complete"] = {
        "score": param_score("required_fields_complete"), "weight": 15}
    params["evidence_grounding"] = {
        "score": param_score("evidence_grounding"), "weight": 15}
    # RAG provenance: full if retrieval returned evidence with scores and
    # no abstention; partial if retrieval abstained but the chapter still
    # has evidence from elsewhere; 0 if there is no evidence at all.
    if retrieval_report is None:
        rag_score = 100.0 if audit.get("checks", {}).get("evidence_grounding") else 0.0
    elif retrieval_report.get("abstained"):
        rag_score = 0.0
    elif retrieval_report.get("evidence"):
        rag_score = 100.0
    else:
        rag_score = 0.0
    params["rag_provenance"] = {"score": rag_score, "weight": 10}
    params["placeholder_free"] = {
        "score": param_score("placeholder_free"), "weight": 10}
    params["cross_chapter_consistency"] = {
        "score": param_score("cross_chapter_consistency"), "weight": 10}
    params["static_source_completeness"] = {
        "score": param_score("static_source_completeness"), "weight": 10}
    params["operational_clarity"] = {
        "score": param_score("operational_clarity", "sop_steps"), "weight": 10}
    params["safety_and_disclaimer"] = {
        "score": param_score("safety_and_disclaimer"), "weight": 5}

    aggregate = sum(p["score"] * p["weight"] for p in params.values()) / 100.0
    return {
        "chapter_id": audit.get("chapter_id", "?"),
        "parameters": params,
        "aggregate": round(aggregate, 2),
        "passed": audit.get("passed", False),
        "hard_fails": errors,
    }


def publication_gate(scores: list[dict]) -> dict:
    """SOP-level publication decision. Never hides a failure behind an average."""
    if not scores:
        return {"publishable": False, "aggregate": 0.0,
                "reasons": ["no chapters scored"], "failed_chapters": []}
    failed = [s["chapter_id"] for s in scores if not s["passed"]]
    aggregate = round(sum(s["aggregate"] for s in scores) / len(scores), 2)
    reasons: list[str] = []
    if failed:
        reasons.append(
            f"chapters failed audit: {', '.join(failed)}")
    if aggregate < PUBLICATION_MIN_AGGREGATE:
        reasons.append(
            f"aggregate {aggregate} is below the publication minimum "
            f"{PUBLICATION_MIN_AGGREGATE}")
    publishable = not failed and aggregate >= PUBLICATION_MIN_AGGREGATE
    if publishable:
        reasons.append(
            f"all chapters passed and aggregate {aggregate} >= "
            f"{PUBLICATION_MIN_AGGREGATE}")
    return {
        "publishable": publishable,
        "aggregate": aggregate,
        "failed_chapters": failed,
        "reasons": reasons,
    }
