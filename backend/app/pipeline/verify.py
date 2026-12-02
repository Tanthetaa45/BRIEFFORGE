"""Deterministic row checks — the last gate before a user sees a row.

Owner: Shivang. Contract: docs/CONTRACTS.md. Spec: section 5.7.
"""
from __future__ import annotations

from ..models import ArtworkElement, BriefRow


def verify(rows: list[BriefRow], elements: list[ArtworkElement]) -> list[BriefRow]:
    """current_value must be on the artwork; IDs must exist; numbers recomputed via units.py;
    new != current unless LEAVE EMPTY/informational; no two rows give one element different values; source non-empty."""
    raise NotImplementedError
