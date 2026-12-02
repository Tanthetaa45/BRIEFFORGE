"""Locator ladder: exact -> RapidFuzz (>= FUZZY_THRESHOLD) -> 8B adjudication over candidate IDs only.
All-occurrences rule; nothing found -> Locator(not_found=True). Never returns an ID not in `elements`.

Owner: Shivang. Contract: docs/CONTRACTS.md. Spec: section 5.3, 10 (M4).
"""
from __future__ import annotations

from ..models import ArtworkElement, EmailChange, Locator


def locate(changes: list[EmailChange], elements: list[ArtworkElement]) -> list[Locator]:
    raise NotImplementedError
