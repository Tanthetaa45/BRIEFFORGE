"""
WHAT THIS FILE IS FOR
  HTTP endpoints for the human-in-the-loop part: submit answers and conflict resolutions,
  return the brief rows + Do-Not-Change list, accept / edit / reject / defer one row, add a
  manual row, and finalize (409 while any row is pending).
  Error mapping: KeyError -> 404, ValueError -> 400, finalize with pending rows -> 409 {"pending": [...]}.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.submit_answers / get_state / decide_row / add_manual_row / finalize

ON THE FRONTEND
  Step 2 "Continue" button (answers), and every Accept / Edit / Reject click and the Finalize
  button in Step 3.

Owner: Anirban. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .. import graph
from ..models import RowStatus

router = APIRouter(prefix="/sessions", tags=["review"])


class AnswersPayload(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict)


class RowDecisionPayload(BaseModel):
    status: RowStatus
    new_value: Optional[str] = None


class ManualRowPayload(BaseModel):
    element: str = Field(min_length=1)
    current_value: str = ""
    new_value: str = Field(min_length=1)
    location: str = Field(min_length=1)
    reason: str = Field(min_length=1)


@router.post("/{session_id}/answers")
def submit_answers(session_id: str, body: AnswersPayload) -> dict[str, str]:
    """Store user answers and conflict resolutions; re-open /analyze to resume."""
    try:
        status = graph.submit_answers(session_id, body.answers)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": status}


@router.post("/{session_id}/brief")
def get_brief(session_id: str) -> dict[str, Any]:
    """Return the current revision brief rows and grouped Do-Not-Change list."""
    try:
        state = graph.get_state(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    return {
        "rows": state.get("rows", []),
        "do_not_change": state.get("do_not_change", []),
    }


@router.patch("/{session_id}/rows/{row_id}")
def decide_row(session_id: str, row_id: str, body: RowDecisionPayload) -> dict[str, Any]:
    """Accept, edit, reject, or defer a single brief row."""
    try:
        return graph.decide_row(session_id, row_id, body.status, body.new_value)
    except KeyError as exc:
        missing = exc.args[0] if exc.args else row_id
        detail = (
            f"Session '{session_id}' not found."
            if missing == session_id
            else f"Row '{row_id}' not found in session '{session_id}'."
        )
        raise HTTPException(status_code=404, detail=detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{session_id}/rows")
def add_manual_row(session_id: str, body: ManualRowPayload) -> dict[str, Any]:
    """Add a reviewer-authored row to the brief."""
    try:
        return graph.add_manual_row(session_id, body.model_dump())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{session_id}/finalize", response_model=None)
def finalize_brief(session_id: str) -> dict[str, int] | JSONResponse:
    """Lock the brief; returns 409 with pending row IDs while any row is still pending."""
    try:
        return graph.finalize(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except ValueError as exc:
        pending = exc.args[0] if exc.args and isinstance(exc.args[0], list) else None
        if pending:
            return JSONResponse(status_code=409, content={"pending": pending})
        detail = "Brief has no rows to finalize yet." if pending == [] else str(exc)
        raise HTTPException(status_code=400, detail=detail) from exc
