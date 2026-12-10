"""Providers: a deterministic mock provider (default) and a real
OpenAI-compatible provider used only when an API key is configured.

Both expose the same interface: generate(prompt_json: str) -> str
(a JSON string). The pipeline never branches on the provider type except
for configuration, so swapping providers cannot silently change the
chapter schema or the audit path.

The mock provider is deterministic: same prompt in, same JSON out.
It builds the chapter JSON from the structured prompt with templates,
which is honest about what it is — a reproducible stand-in for a model,
not a model. Fault injection hooks (fault="malformed" etc.) exist ONLY
for the automated fault-injection tests; they are never used in a real run.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from .config import (
    DEFAULT_LLM_BASE_URL,
    DEFAULT_LLM_MODEL,
    LLM_MAX_RETRIES,
    LLM_TIMEOUT_SECONDS,
    PROVIDER_ENV_BASE_URL,
    PROVIDER_ENV_KEY,
    PROVIDER_ENV_MODEL,
)
from .errors import GenerationError, ProviderConfigError, ProviderTimeoutError


class Provider:
    name = "base"
    model = "base"

    def generate(self, prompt_json: str) -> str:
        raise NotImplementedError


class MockProvider(Provider):
    """Deterministic template-based provider. No network, no credentials.

    The prompt is a JSON object with the parsed chapter + RAG evidence.
    The mock renders the chapter JSON from it. `fault` injects a broken
    output for fault-injection tests: "malformed", "truncated",
    "placeholder", "unsupported".
    """

    name = "mock"
    model = "mock-deterministic-v1"

    def __init__(self, fault: str | None = None):
        self.fault = fault

    def generate(self, prompt_json: str) -> str:
        try:
            prompt = json.loads(prompt_json)
        except json.JSONDecodeError as exc:
            raise GenerationError(f"mock provider received bad prompt JSON: {exc}") from exc
        chapter = build_chapter_from_prompt(prompt)
        if self.fault == "placeholder":
            chapter["objective"] = "[TODO: objective to be filled in]"
            chapter["sections"][0]["body"] = "[TODO: fill in] [TODO: fill in]"
        if self.fault == "unsupported":
            chapter["evidence"] = []
        text = json.dumps(chapter, indent=2, sort_keys=True)
        if self.fault == "malformed":
            text = text[: len(text) // 2] + "  \"broken\": "
        if self.fault == "truncated":
            text = text[: len(text) // 2]
        return text


def build_chapter_from_prompt(prompt: dict) -> dict:
    """Render a chapter JSON from the structured prompt (mock generation)."""
    parsed = prompt["parsed"]
    evidence = prompt.get("evidence", [])
    run_id = prompt.get("run_id", "")
    chapter_id = parsed["chapter_id"]

    sections = []
    for sec in parsed["sections"]:
        entry = {
            "section_id": sec["section_id"],
            "heading": sec["heading"],
            "body": sec["body"],
        }
        if sec.get("steps"):
            entry["steps"] = [s["action"] for s in sec["steps"]]
        sections.append(entry)

    sop_steps = []
    for i, st in enumerate(parsed.get("steps", []), start=1):
        sop_steps.append({
            "step_no": i,
            "action": st["action"],
            "actor": actor_for_step(chapter_id, st["action"]),
            "timing": timing_for_step(chapter_id, i),
        })
    if not sop_steps:
        sop_steps = [{
            "step_no": 1,
            "action": "Follow the steps in this chapter in order and hand off to a human professional.",
            "actor": "First responder",
            "timing": "Immediately",
        }]

    resources = []
    for res in prompt.get("resources", []):
        resources.append(res)

    prohibitions = extract_prohibitions(parsed["raw_text"])
    if not prohibitions:
        prohibitions = ["Never diagnose a mental illness or replace professional help."]

    ev = []
    for item in evidence:
        ev.append({
            "source_id": item["source_id"],
            "claim": item["claim"],
            "provision": item["provision"],
            "url": item["url"],
            "page": item.get("section", ""),
        })

    return {
        "chapter_id": chapter_id,
        "title": parsed["title"],
        "objective": parsed["objective"] or f"Chapter {chapter_id} of the SOP.",
        "version": prompt.get("manual_version", "1.0.0"),
        "source_pdf": parsed["source_pdf"],
        "source_pages": parsed["source_pages"],
        "sections": sections,
        "sop_steps": sop_steps,
        "risk_levels": parsed["risk_levels"],
        "escalation": prompt.get("escalation", {
            "human_handoff": "Hand off to the on-call counsellor and confirm they have taken responsibility.",
            "timeline": "Immediately for CRISIS, within one hour for HIGH, same day for MODERATE, within 24 hours for LOW.",
        }),
        "resources": resources,
        "prohibitions": prohibitions,
        "disclaimer": prompt.get("disclaimer", ""),
        "evidence": ev,
        "generated_by": {
            "provider": "mock",
            "model": MockProvider.model,
            "run_id": run_id,
        },
    }


def actor_for_step(chapter_id: str, action: str) -> str:
    text = action.lower()
    if "112" in text or "emergency services" in text:
        return "First responder"
    if "counsellor" in text:
        return "First responder and on-call counsellor"
    if "document" in text or "record" in text:
        return "First responder"
    if chapter_id == "CH-04":
        return "First responder"
    if chapter_id == "CH-05":
        return "SOP owner"
    return "First responder"


def timing_for_step(chapter_id: str, step_no: int) -> str:
    if chapter_id == "CH-03":
        return {1: "Immediately", 2: "Immediately", 3: "Immediately",
                4: "After steps 1 to 3"}.get(step_no, "Immediately")
    if chapter_id == "CH-01":
        return "At the start of any response"
    return "As directed in the chapter"


def extract_prohibitions(raw_text: str) -> list[str]:
    """Sentences starting with 'Never' — the manual's own prohibitions."""
    import re
    found: list[str] = []
    for m in re.finditer(r"Never [^.]+\.", raw_text):
        sentence = m.group(0).strip()
        if sentence not in found:
            found.append(sentence)
    return found[:8]


class OpenAIProvider(Provider):
    """Real OpenAI-compatible chat-completions provider (urllib, stdlib only).

    Reads SOP_LLM_API_KEY (or OPENAI_API_KEY), SOP_LLM_BASE_URL
    (default https://api.openai.com/v1), SOP_LLM_MODEL (default gpt-4o-mini).
    Timeout + retry with back-off; raises ProviderTimeoutError when the
    retry budget is exhausted. The API key is never logged or stored.
    """

    name = "openai"

    def __init__(self, api_key: str | None = None, base_url: str | None = None,
                 model: str | None = None, timeout: int = LLM_TIMEOUT_SECONDS,
                 max_retries: int = LLM_MAX_RETRIES):
        self.api_key = api_key or os.environ.get(PROVIDER_ENV_KEY) \
            or os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise ProviderConfigError(
                f"OpenAI provider requested but no API key is set "
                f"(set {PROVIDER_ENV_KEY} in .env)")
        self.base_url = (base_url or os.environ.get(PROVIDER_ENV_BASE_URL)
                         or DEFAULT_LLM_BASE_URL).rstrip("/")
        self.model = model or os.environ.get(PROVIDER_ENV_MODEL) or DEFAULT_LLM_MODEL
        self.timeout = timeout
        self.max_retries = max_retries

    def generate(self, prompt_json: str) -> str:
        try:
            prompt = json.loads(prompt_json)
        except json.JSONDecodeError as exc:
            raise GenerationError(f"provider received bad prompt JSON: {exc}") from exc
        system = ("You convert a parsed SOP chapter into the exact JSON schema "
                  "given in the prompt. Return ONLY valid JSON, no markdown, no "
                  "commentary. Never invent helpline numbers, law sections or "
                  "citations; use only the evidence supplied in the prompt. If the "
                  "evidence is missing for a claim, leave that claim out.")
        user = json.dumps(prompt, indent=2)
        payload = json.dumps({
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": 2048,
            "response_format": {"type": "json_object"},
        }).encode("utf-8")

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                req = urllib.request.Request(
                    f"{self.base_url}/chat/completions",
                    data=payload,
                    headers={"Content-Type": "application/json",
                             "Authorization": f"Bearer {self.api_key}"},
                    method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                content = data["choices"][0]["message"]["content"]
                json.loads(content)  # must be valid JSON
                return content
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError,
                    KeyError, IndexError) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(2 ** attempt)
        raise ProviderTimeoutError(
            f"LLM provider failed after {self.max_retries + 1} attempts: {last_error}")


class TimeoutFaultProvider(Provider):
    """Test-only provider that always times out (fault-injection scenario 8)."""

    name = "timeout-fault"
    model = "timeout-fault-v1"

    def generate(self, prompt_json: str) -> str:
        raise ProviderTimeoutError(
            "simulated provider timeout: retry budget exhausted")


def get_provider(name: str, fault: str | None = None) -> Provider:
    if name == "mock":
        return MockProvider(fault=fault)
    if name == "openai":
        return OpenAIProvider()
    if name == "timeout-fault":
        return TimeoutFaultProvider()
    raise ProviderConfigError(f"unknown provider {name!r} (use mock or openai)")
