"""
WHAT THIS FILE IS FOR
  Reconciliation: compares what the email says, what the artwork shows and what the content sheet
  says, and produces Conflicts (value mismatch, not found, ambiguous, sheet vs artwork, overlapping
  instructions, text fidelity, claim conflict) and at most 6 Questions for information nobody gave
  us. Every conflict carries evidence and a default option; every question has a default and a
  one-line reason. Re-run after the user answers, until nothing blocking remains.
  STUB: signatures only; implementation is Shivang's task 4.

WHERE IT SITS IN THE WORKFLOW
  graph node `reconcile`: changes, locators, implied, elements, sheet, answers
      -> reconcile() -> state.conflicts, state.questions
      -> has_blocking()? yes -> ask_user interrupt (graph pauses) -> answers -> reconcile again
                         no  -> assemble

ON THE FRONTEND
  Step 2 "Check": the Conflicts tab ("Email says / Artwork says" cards with one-click options) and
  the Questions tab (cards with a reason and a pre-selected default, plus "Continue with defaults").

Owner: Shivang. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from ..models import ArtworkElement, Conflict, EmailChange, ImpliedChange, Locator, Question


def reconcile(changes: list[EmailChange], locators: list[Locator], implied: list[ImpliedChange],
              elements: list[ArtworkElement], sheet: dict | None, answers: dict[str, str]
              ) -> tuple[list[Conflict], list[Question]]:
    raise NotImplementedError


def has_blocking(conflicts: list[Conflict], questions: list[Question], answers: dict[str, str]) -> bool:
    raise NotImplementedError
