"""
WHAT THIS FILE IS FOR
  The Ripple Engine — finds every change the email did NOT mention but that follows from it.
  Part 1: runs the handlers named in knowledge/ripple_rules.yaml (ounce equivalent, servings,
  ingredient order, sugar values, no-added-sugar claim, barcode quiet zone...), maths via units.py.
  Part 2: one LLM call proposing extra affected elements; each must cite a real element id and a
  verbatim evidence quote, is capped at confidence 0.7 and badged "AI-suggested".
  STUB: signature only; implementation is Tanmay's task 3.

WHERE IT SITS IN THE WORKFLOW
  graph node `ripple`: (changes from email_parser, locators from locator, elements from extract)
      -> ripple() -> state.implied (I1..In) -> conflicts.py (questions the rules need)
      -> assemble.py (turns them into brief rows) -> verify.py

ON THE FRONTEND
  Every blue "Implied (rule)" and purple "AI-suggested" row in the review table, with its reason,
  e.g. "Servings per container: 8 -> about 7 (600 g / 85 g serving)".

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from ..models import ArtworkElement, EmailChange, ImpliedChange, Locator


def ripple(changes: list[EmailChange], locators: list[Locator], elements: list[ArtworkElement],
           answers: dict[str, str] | None = None, use_llm: bool = True) -> list[ImpliedChange]:
    raise NotImplementedError
