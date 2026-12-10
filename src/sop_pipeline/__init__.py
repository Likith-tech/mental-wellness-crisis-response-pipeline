"""SOP Pipeline — turns a folder of SOP chapter PDFs into structured chapter JSON.

Modes: generate, audit, both. Mock LLM provider by default; optional
OpenAI-compatible provider when SOP_LLM_API_KEY is set.
"""
from __future__ import annotations

__version__ = "1.0.0"
__all__ = ["__version__"]
