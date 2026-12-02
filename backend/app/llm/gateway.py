"""LLM provider wrapper: Groq client, tenacity retries, Pydantic validation + one repair retry,
disk cache keyed by hash(model, system, user) in data/llm_cache/ — with DEMO_OFFLINE=1 only the cache is used.

Owner: Tanmay. Contract: docs/CONTRACTS.md. Spec: section 4.5, 12.
"""
from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


def complete_json(system: str, user: str, *, model: str | None = None, schema: type | None = None,
                  temperature: float = 0.0) -> dict | list:
    """Return parsed JSON (validated against `schema` when given). Cached on disk; offline-safe."""
    raise NotImplementedError
