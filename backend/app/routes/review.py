"""
WHAT THIS FILE IS FOR
  HTTP endpoints for the human-in-the-loop part: submit answers and conflict resolutions,
  build/rebuild the brief, accept / edit / reject one row, add a manual row, finalize (409 while
  any row is pending).
  STUB: router only; implementation is Somya's tasks 1-2.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.submit_answers / decide_row / add_manual_row / finalize

ON THE FRONTEND
  Step 2 "Continue" button (answers), and every Accept / Edit / Reject click and the Finalize
  button in Step 3.

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/sessions", tags=["review"])
