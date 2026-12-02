"""
WHAT THIS FILE IS FOR
  HTTP endpoints for the human-in-the-loop part: retrieve issues (conflicts + questions) and
  the current brief (rows + Do-Not-Change), submit answers and conflict resolutions, accept /
  edit / reject one row, add a manual row, finalize (409 while any row is pending).
  Error mapping: KeyError -> 404, ValueError -> 400, finalize with pending rows -> 409 {"pending": [...]}.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.get_state / submit_answers / decide_row / add_manual_row / finalize

ON THE FRONTEND
  Step 2 "Check" (Conflicts & Questions tabs, "Continue" button), and Step 3 "Review" (six-column
  table, Do-Not-Change drawer, Accept / Edit / Reject clicks, Finalize button).

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from .. import graph

log = logging.getLogger("briefforge.routes.review")

router = APIRouter(prefix="/sessions", tags=["review"])


def _load_state(session_id: str, action: str) -> graph.AgentState:
    """Load session state via graph.py, mapping unknown sessions to 404 and failures to 500."""
    try:
        return graph.get_state(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to %s for session %s", action, session_id)
        raise HTTPException(status_code=500, detail=f"Could not {action}.") from exc


@router.get("/{session_id}/issues")
def get_session_issues(session_id: str) -> dict[str, Any]:
    """Return the session's current conflicts and follow-up questions (read-only)."""
    state = _load_state(session_id, "load session issues")
    return {
        "conflicts": list(state.get("conflicts", [])),
        "questions": list(state.get("questions", [])),
    }


@router.post("/{session_id}/brief")
def get_session_brief(session_id: str) -> dict[str, Any]:
    """Return the session's current brief rows and Do-Not-Change groups (read-only)."""
    state = _load_state(session_id, "load session brief")
    return {
        "rows": list(state.get("rows", [])),
        "do_not_change": list(state.get("do_not_change", [])),
    }
