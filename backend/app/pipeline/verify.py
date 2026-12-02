"""
WHAT THIS FILE IS FOR
  The last gate before a row reaches the user. Deterministic checks on every BriefRow: the current
  value really is on the artwork at the cited element IDs; every ID exists; numeric values are
  recomputed with units.py (code wins); new value differs from current unless LEAVE EMPTY /
  informational; no two rows give one element different values; every row has a source.
  Failing rows are fixed or flagged low-confidence, never hidden.
  STUB: signature only; implementation is Shivang's task 2.

WHERE IT SITS IN THE WORKFLOW
  graph node `verify`: rows from assemble.py -> verify() -> rows (with flags) -> review interrupt

ON THE FRONTEND
  The red "low confidence" / amber "check this" chips and the flags on rows; it is why a row can
  never show a current value that is not really printed on the pack.

Owner: Shivang. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from ..models import ArtworkElement, BriefRow


def verify(rows: list[BriefRow], elements: list[ArtworkElement]) -> list[BriefRow]:
    """current_value must be on the artwork; IDs must exist; numbers recomputed via units.py;
    new != current unless LEAVE EMPTY/informational; no two rows give one element different values; source non-empty."""
    raise NotImplementedError
