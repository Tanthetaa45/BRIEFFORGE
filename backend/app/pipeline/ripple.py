"""Ripple engine: evaluate knowledge/ripple_rules.yaml handlers, then one LLM proposal call
(origin=ai_suggested, confidence <= 0.7, must cite real element IDs + verbatim evidence).

Owner: Tanmay. Contract: docs/CONTRACTS.md. Spec: section 5.4, 10 (M5).
"""
from __future__ import annotations

from ..models import ArtworkElement, EmailChange, ImpliedChange, Locator


def ripple(changes: list[EmailChange], locators: list[Locator], elements: list[ArtworkElement],
           answers: dict[str, str] | None = None, use_llm: bool = True) -> list[ImpliedChange]:
    raise NotImplementedError
