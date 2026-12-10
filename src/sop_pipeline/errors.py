"""Typed errors. The pipeline distinguishes bad input, provider failure,
generation failure and audit failure so the CLI can map each to an exit code
and so one chapter's failure never stops unrelated chapters.
"""
from __future__ import annotations


class PipelineError(Exception):
    """Base class for all pipeline errors."""


class BadInputError(PipelineError):
    """Missing manual/schema/corpus, bad chapter id, bad flags (exit 1)."""


class IngestError(PipelineError):
    """A PDF could not be read (missing, encrypted, no extractable text)."""


class GenerationError(PipelineError):
    """The provider returned unusable output (malformed/truncated JSON)."""


class ProviderError(PipelineError):
    """The LLM provider failed (exit 3)."""


class ProviderTimeoutError(ProviderError):
    """Provider timed out and exhausted its retry budget."""


class ProviderConfigError(ProviderError):
    """Provider requested but not configured (e.g. no API key)."""


class AuditError(PipelineError):
    """Raised only when audit itself cannot run; audit *failures* are results,
    not exceptions, so they never stop other chapters."""
