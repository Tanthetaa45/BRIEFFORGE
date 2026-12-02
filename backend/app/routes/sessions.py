"""
WHAT THIS FILE IS FOR
  HTTP endpoints for creating and running a session: upload artwork + email (+ sheet), the
  one-click sample session, the SSE /analyze stream, extracted elements, page PNGs, full state.
  Calls graph.py's session interface directly (implemented): create_session / create_sample_session,
  run_until_interrupt for the SSE stream, get_state, extract.render_page for page images.
  STUB: router only; implementation is Anirban's.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.create_session / create_sample_session / run_until_interrupt / get_state
                                      -> extract.render_page for page images

ON THE FRONTEND
  Step 1 "Upload" (drop zones, "Try with the Dancing Fish sample") and the live progress / changes
  list in Step 2, fed by the SSE stream.

Owner: Anirban. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/sessions", tags=["sessions"])
