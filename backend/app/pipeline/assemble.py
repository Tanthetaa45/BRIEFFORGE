"""
WHAT THIS FILE IS FOR
  Builds the final brief: one BriefRow per change with the six required columns (requested
  changes + implied changes + rows from the user's answers), ordered by theme then panel; and the
  grouped Do-Not-Change list (every element no row touches, plus "adjacent, do not move"
  neighbours and the barcode quiet-zone rule).
  STUB: signature only; implementation is Shivang's task 5.

WHERE IT SITS IN THE WORKFLOW
  graph node `assemble`: changes, locators, implied, conflicts, answers, elements
      -> assemble() -> state.rows, state.do_not_change -> verify.py -> review interrupt
  Re-run when the user edits an answer or adds a manual row.

ON THE FRONTEND
  Step 3 "Review": every row of the six-column table, and the "Do not change" drawer grouped as
  Brand identity / Product identity / Nutrition / Claims / Dieline marks.

Owner: Shivang. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from ..models import ArtworkElement, BriefRow, Conflict, DoNotChange, EmailChange, ImpliedChange, Locator


def assemble(changes: list[EmailChange], locators: list[Locator], implied: list[ImpliedChange],
             conflicts: list[Conflict], answers: dict[str, str], elements: list[ArtworkElement]
             ) -> tuple[list[BriefRow], list[DoNotChange]]:
    raise NotImplementedError
