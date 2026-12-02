"""
WHAT THIS FILE IS FOR
  HTTP endpoints for creating and running a session: upload artwork + email (+ sheet), the
  one-click sample session, the SSE /analyze stream, extracted elements, page PNGs, issues,
  and full state. Calls graph.py's session interface directly: create_session /
  create_sample_session, run_until_interrupt for the SSE stream, get_state, and
  extract.render_page for page images.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.create_session / create_sample_session / run_until_interrupt / get_state
                                      -> extract.render_page for page images

ON THE FRONTEND
  Step 1 "Upload" (drop zones, "Try with the Dancing Fish sample") and the live progress / changes
  list in Step 2, fed by the SSE stream.

Owner: Anirban. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from .. import config, db, graph
from ..pipeline import extract

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _get_session_or_404(session_id: str) -> dict[str, Any]:
    try:
        return db.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc


def _get_state_or_404(session_id: str) -> dict[str, Any]:
    try:
        return dict(graph.get_state(session_id))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc


@router.post("")
async def create_session(
    artwork: UploadFile = File(...),
    email: str = Form(...),
    sheet: UploadFile | None = File(None),
) -> dict[str, str]:
    """Create a session from an uploaded artwork PDF, change-request email, and optional sheet."""
    email_text = email.strip()
    if not email_text:
        raise HTTPException(status_code=400, detail="Email text must not be empty.")

    pdf_bytes = await artwork.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded artwork PDF is empty.")

    upload_dir = config.SESSIONS_DIR / uuid.uuid4().hex[:12]
    upload_dir.mkdir(parents=True, exist_ok=True)

    pdf_path = upload_dir / "artwork.pdf"
    pdf_path.write_bytes(pdf_bytes)

    sheet_path: Path | None = None
    if sheet is not None and sheet.filename:
        sheet_bytes = await sheet.read()
        if sheet_bytes:
            suffix = Path(sheet.filename).suffix or ".xlsx"
            sheet_path = upload_dir / f"content_sheet{suffix}"
            sheet_path.write_bytes(sheet_bytes)

    session_id = graph.create_session(pdf_path, email_text, sheet_path)
    return {"session_id": session_id}


@router.post("/sample")
def create_sample_session() -> dict[str, str]:
    """Create a one-click session using the bundled Dancing Fish sample."""
    return {"session_id": graph.create_sample_session()}


@router.get("/{session_id}/analyze")
async def analyze_session(session_id: str) -> StreamingResponse:
    """Stream pipeline progress events over SSE until the next human pause or completion."""
    _get_session_or_404(session_id)

    async def event_stream() -> AsyncIterator[str]:
        async for event in graph.run_until_interrupt(session_id):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{session_id}/state")
def get_session_state(session_id: str) -> dict[str, Any]:
    """Return the full session state dictionary."""
    return _get_state_or_404(session_id)


@router.get("/{session_id}/elements")
def get_session_elements(session_id: str) -> dict[str, Any]:
    """Return extracted artwork elements, page dimensions, and extraction warnings."""
    state = _get_state_or_404(session_id)
    return {
        "elements": state.get("elements", []),
        "page_sizes": state.get("page_sizes", []),
        "warnings": state.get("warnings", []),
    }


@router.get("/{session_id}/pages/{page_no}.png")
def get_session_page_png(
    session_id: str,
    page_no: int,
    dpi: int = Query(150, ge=36, le=600),
) -> FileResponse:
    """Render and return one artwork page as a PNG image."""
    if page_no < 1:
        raise HTTPException(status_code=400, detail="Page number must be at least 1.")
    session = _get_session_or_404(session_id)
    pdf_path = Path(session["pdf_path"])
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="Artwork PDF file not found on disk.")
    try:
        png_path = extract.render_page(pdf_path, page_no, dpi=dpi)
    except IndexError as exc:
        raise HTTPException(status_code=404, detail=f"Page {page_no} does not exist.") from exc
    return FileResponse(png_path, media_type="image/png")


@router.get("/{session_id}/issues")
def get_session_issues(session_id: str) -> dict[str, Any]:
    """Return detected conflicts and follow-up questions for the session."""
    state = _get_state_or_404(session_id)
    return {
        "conflicts": state.get("conflicts", []),
        "questions": state.get("questions", []),
    }
