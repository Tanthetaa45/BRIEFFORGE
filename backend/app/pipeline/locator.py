"""
WHAT THIS FILE IS FOR
  Finds WHERE on the artwork each requested change lands, returning every occurrence.
  Ladder: exact match on normalised text -> RapidFuzz fuzzy match (>= FUZZY_THRESHOLD) -> LLM
  adjudication only when several candidates remain, and the LLM may only return IDs from the
  candidate list (closed-world rule). For inline edits (oil / honey inside the ingredient block)
  it returns the exact phrase as matched_text. Nothing found -> Locator(not_found=True), which
  becomes a visible conflict, never a silent skip.
  STUB: signature only; implementation is Shivang's task 1.

WHERE IT SITS IN THE WORKFLOW
  graph node `locate`: changes (email_parser) + elements (extract) -> locate() -> state.locators
      -> ripple.py, conflicts.py, assemble.py (element_ids + current values for each row)

ON THE FRONTEND
  The coloured highlight boxes on the artwork that light up as soon as changes are found, and the
  "how it was matched: exact / fuzzy" evidence chip on each row.

Owner: Shivang. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from ..models import ArtworkElement, EmailChange, Locator


def locate(changes: list[EmailChange], elements: list[ArtworkElement]) -> list[Locator]:
    raise NotImplementedError
