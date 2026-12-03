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
from typing import Any, cast

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .. import graph
from ..models import RowStatus

log = logging.getLogger("briefforge.routes.review")

router = APIRouter(prefix="/sessions", tags=["review"])


class AnswersRequest(BaseModel):
    answers: dict[str, str]


class RowDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    new_value: str | None = None


class ManualRowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    element: str
    current_value: str
    new_value: str
    location: str
    reason: str
    theme: str = "other"
    element_ids: list[str] = Field(default_factory=list)


class DoNotChangeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    group: str
    element_ids: list[str]
    note: str = ""


class DoNotChangeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    element_ids: list[str] | None = None
    note: str | None = None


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


@router.post("/{session_id}/answers")
def submit_session_answers(session_id: str, body: AnswersRequest) -> dict[str, str]:
    """Store answers and conflict resolutions; the next /analyze resumes the graph."""
    state = _load_state(session_id, "submit session answers")
    status = state.get("status")
    if status == "final":
        raise HTTPException(status_code=400, detail="The brief is final; answers can no longer be changed.")
    if status not in ("needs_input", "in_review"):
        raise HTTPException(
            status_code=400,
            detail="Answers can only be submitted when the session is awaiting input or in review.",
        )

    try:
        new_status = graph.submit_answers(session_id, body.answers)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to submit answers for session %s", session_id)
        raise HTTPException(status_code=500, detail="Could not submit answers.") from exc

    return {"status": new_status}


@router.patch("/{session_id}/rows/{row_id}")
def decide_session_row(session_id: str, row_id: str, body: RowDecisionRequest) -> dict[str, Any]:
    """Accept, edit, reject, or defer one brief row during review."""
    state = _load_state(session_id, "update brief row")
    session_status = state.get("status")
    if session_status == "final":
        raise HTTPException(
            status_code=400,
            detail="The brief is finalized and locked; rows can no longer be changed.",
        )
    if session_status != "in_review":
        raise HTTPException(
            status_code=400,
            detail="Rows can only be updated while the session is in review.",
        )

    try:
        return graph.decide_row(
            session_id,
            row_id,
            cast(RowStatus, body.status),
            new_value=body.new_value,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Row '{row_id}' not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to update row %s for session %s", row_id, session_id)
        raise HTTPException(status_code=500, detail="Could not update brief row.") from exc


@router.post("/{session_id}/rows")
def add_session_manual_row(session_id: str, body: ManualRowRequest) -> dict[str, Any]:
    """Add a reviewer-written manual row during review."""
    state = _load_state(session_id, "add manual row")
    session_status = state.get("status")
    if session_status == "final":
        raise HTTPException(
            status_code=400,
            detail="The brief is finalized and locked; manual rows can no longer be added.",
        )
    if session_status != "in_review":
        raise HTTPException(
            status_code=400,
            detail="Manual rows can only be added while the session is in review.",
        )

    cleaned: dict[str, Any] = {}
    for field_name in ("element", "current_value", "new_value", "location", "reason"):
        value = getattr(body, field_name).strip()
        if not value:
            raise HTTPException(status_code=400, detail=f"Field '{field_name}' must not be empty.")
        cleaned[field_name] = value

    cleaned["theme"] = body.theme.strip() or "other"
    cleaned["element_ids"] = list(body.element_ids)

    try:
        return graph.add_manual_row(session_id, cleaned)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to add manual row for session %s", session_id)
        raise HTTPException(status_code=500, detail="Could not add manual row.") from exc


@router.post("/{session_id}/do-not-change")
def add_session_do_not_change(
    session_id: str, body: DoNotChangeCreateRequest
) -> dict[str, Any]:
    """Create a custom Do-Not-Change group during review."""
    state = _load_state(session_id, "create Do-Not-Change group")
    session_status = state.get("status")
    if session_status == "final":
        raise HTTPException(
            status_code=400,
            detail="The brief is finalized and locked; Do-Not-Change groups can no longer be modified.",
        )
    if session_status != "in_review":
        raise HTTPException(
            status_code=400,
            detail="Do-Not-Change groups can only be modified while the session is in review.",
        )

    try:
        created, all_groups = graph.add_do_not_change_group(
            session_id,
            body.group,
            body.element_ids,
            note=body.note,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except graph.ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to create Do-Not-Change group for session %s", session_id)
        raise HTTPException(status_code=500, detail="Could not create Do-Not-Change group.") from exc

    return {"group": created, "do_not_change": all_groups}


@router.patch("/{session_id}/do-not-change/{group}")
def update_session_do_not_change(
    session_id: str, group: str, body: DoNotChangeUpdateRequest
) -> dict[str, Any]:
    """Update a custom Do-Not-Change group's note and/or element IDs during review."""
    state = _load_state(session_id, "update Do-Not-Change group")
    session_status = state.get("status")
    if session_status == "final":
        raise HTTPException(
            status_code=400,
            detail="The brief is finalized and locked; Do-Not-Change groups can no longer be modified.",
        )
    if session_status != "in_review":
        raise HTTPException(
            status_code=400,
            detail="Do-Not-Change groups can only be modified while the session is in review.",
        )

    try:
        updated, all_groups = graph.update_do_not_change_group(
            session_id,
            group,
            element_ids=body.element_ids,
            note=body.note,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Do-Not-Change group '{group}' not found.") from exc
    except graph.ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to update Do-Not-Change group %s for session %s", group, session_id)
        raise HTTPException(status_code=500, detail="Could not update Do-Not-Change group.") from exc

    return {"group": updated, "do_not_change": all_groups}


@router.delete("/{session_id}/do-not-change/{group}")
def delete_session_do_not_change(session_id: str, group: str) -> dict[str, Any]:
    """Delete a custom Do-Not-Change group during review (reserved groups cannot be deleted)."""
    state = _load_state(session_id, "delete Do-Not-Change group")
    session_status = state.get("status")
    if session_status == "final":
        raise HTTPException(
            status_code=400,
            detail="The brief is finalized and locked; Do-Not-Change groups can no longer be modified.",
        )
    if session_status != "in_review":
        raise HTTPException(
            status_code=400,
            detail="Do-Not-Change groups can only be modified while the session is in review.",
        )

    try:
        deleted, remaining = graph.delete_do_not_change_group(session_id, group)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Do-Not-Change group '{group}' not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to delete Do-Not-Change group %s for session %s", group, session_id)
        raise HTTPException(status_code=500, detail="Could not delete Do-Not-Change group.") from exc

    return {"deleted": deleted, "do_not_change": remaining}


@router.post("/{session_id}/finalize", response_model=None)
def finalize_session(session_id: str) -> dict[str, int] | JSONResponse:
    """Lock the brief after all rows have been decided, returning final_version or 409 pending."""
    state = _load_state(session_id, "finalize session")
    session_status = state.get("status")
    if session_status == "final":
        raise HTTPException(status_code=400, detail="The brief is already finalized.")
    if session_status != "in_review":
        raise HTTPException(
            status_code=400,
            detail="The brief can only be finalized while the session is in review.",
        )

    try:
        return graph.finalize(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except ValueError as exc:
        if exc.args and isinstance(exc.args[0], list):
            pending = [str(row_id) for row_id in exc.args[0]]
            if pending:
                return JSONResponse(status_code=409, content={"pending": pending})
            raise HTTPException(status_code=400, detail="Cannot finalize a brief with no rows.") from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to finalize session %s", session_id)
        raise HTTPException(status_code=500, detail="Could not finalize brief.") from exc
