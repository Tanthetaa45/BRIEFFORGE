"""Reconcile email vs artwork vs content sheet -> Conflicts (6 kinds + claim_conflict) and <= 6 Questions,
each with evidence, options and a default. Re-run after answers until nothing blocking remains.

Owner: Shivang. Contract: docs/CONTRACTS.md. Spec: section 5.5, 5.6, 10 (M6).
"""
from __future__ import annotations

from ..models import ArtworkElement, Conflict, EmailChange, ImpliedChange, Locator, Question


def reconcile(changes: list[EmailChange], locators: list[Locator], implied: list[ImpliedChange],
              elements: list[ArtworkElement], sheet: dict | None, answers: dict[str, str]
              ) -> tuple[list[Conflict], list[Question]]:
    raise NotImplementedError


def has_blocking(conflicts: list[Conflict], questions: list[Question], answers: dict[str, str]) -> bool:
    raise NotImplementedError
