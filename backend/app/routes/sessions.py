"""
WHAT THIS FILE IS FOR
  HTTP endpoints for creating and running a session: upload artwork + email (+ sheet), the
  one-click sample session, the SSE /analyze stream, extracted elements, page PNGs, full state.
  First version answers from tests/fixtures/sample_state.json so the frontend can be built at once;
  later it calls graph.py's session interface.
  STUB: router only; implementation is Somya's tasks 1-2.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.run_until_interrupt / get_state (Tanmay)
                                      -> extract.render_page for page images

ON THE FRONTEND
  Step 1 "Upload" (drop zones, "Try with the Dancing Fish sample") and the live progress / changes
  list in Step 2, fed by the SSE stream.

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/sessions", tags=["sessions"])
