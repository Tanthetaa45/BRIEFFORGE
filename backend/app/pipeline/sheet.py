"""
WHAT THIS FILE IS FOR
  Reads the optional content-sheet XLSX (the brand's master copy) into a fixed set of fields
  (net weight, ingredients, allergens, servings, serving size, UPC, marketing copy, claims,
  nutrition values), each with its cell reference such as "Content Sheet - US!B26".
  STUB: signature only; implementation is Shivang's task 3.

WHERE IT SITS IN THE WORKFLOW
  graph node `extract` (alongside the PDF) -> read_sheet() -> state.sheet
      -> conflicts.py compares sheet vs artwork vs email

ON THE FRONTEND
  Step 1: the optional third drop zone. Step 2: "Content sheet says" lines on conflict cards,
  with the cell reference, e.g. "Honey (9%) — Content Sheet - US!B26".

Owner: Shivang. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from pathlib import Path


def read_sheet(path: str | Path) -> dict[str, dict]:
    """e.g. {"ingredients": {"value": "INGREDIENTS: ...", "cell": "Content Sheet - US!B26"}, ...}"""
    raise NotImplementedError
