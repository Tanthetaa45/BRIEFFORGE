"""
WHAT THIS FILE IS FOR
  HTTP endpoints for creating and running a session: upload artwork + email (+ sheet), the
  one-click sample session, the SSE /analyze stream, extracted elements, page PNGs, full state.
  Calls graph.py's session interface directly: create_session / create_sample_session,
  run_until_interrupt for the SSE stream, get_state, extract.render_page for page images.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.create_session / create_sample_session / run_until_interrupt / get_state
                                      -> extract.render_page for page images

ON THE FRONTEND
  Step 1 "Upload" (drop zones, "Try with the Dancing Fish sample") and the live progress / changes
  list in Step 2, fed by the SSE stream.

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import logging
import shutil
import uuid
from pathlib import Path
from typing import Any

import pymupdf
from fastapi import APIRouter, File, Form, HTTPException, Path as PathParam, Query, UploadFile
from fastapi.responses import FileResponse

from .. import config, graph
from ..pipeline.extract import extract, render_page

log = logging.getLogger("briefforge.routes.sessions")

router = APIRouter(prefix="/sessions", tags=["sessions"])

_PDF_MAGIC = b"%PDF-"
_INTERNAL_STATE_KEYS = frozenset({"pdf_path", "sheet_path"})


def _validate_pdf(pdf_bytes: bytes) -> None:
    """Validate that uploaded artwork bytes form a non-empty, readable PDF with at least one page."""
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded artwork file is empty.")
    if _PDF_MAGIC not in pdf_bytes[:1024]:
        raise HTTPException(status_code=400, detail="Uploaded artwork must be a valid PDF file.")
    try:
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            if doc.page_count < 1:
                raise HTTPException(status_code=400, detail="Uploaded PDF contains no pages.")
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — malformed PDF stream
        raise HTTPException(status_code=400, detail="Uploaded artwork could not be read as a valid PDF.") from exc


def _create_upload_dir() -> Path:
    """Create a fresh, unique directory directly under config.SESSIONS_DIR."""
    base = config.SESSIONS_DIR.resolve()
    base.mkdir(parents=True, exist_ok=True)
    for _ in range(10):
        upload_id = uuid.uuid4().hex[:12]
        target = (base / upload_id).resolve()
        if target.parent != base:
            continue
        try:
            target.mkdir(parents=False, exist_ok=False)
            return target
        except FileExistsError:
            continue
    raise RuntimeError("Could not allocate a unique upload directory.")


@router.post("")
async def create_session(
    artwork: UploadFile = File(...),
    email: str = Form(...),
    sheet: UploadFile | None = File(None),
) -> dict[str, str]:
    """Upload artwork PDF, email text, and optional content sheet, then register via graph.py."""
    email_text = email.strip()
    if not email_text:
        raise HTTPException(status_code=400, detail="Email text is required.")

    pdf_bytes = await artwork.read()
    _validate_pdf(pdf_bytes)

    sheet_bytes: bytes | None = None
    if sheet is not None:
        sheet_bytes = await sheet.read()
        if not sheet_bytes:
            raise HTTPException(status_code=400, detail="Uploaded content sheet is empty.")

    upload_dir: Path | None = None
    try:
        upload_dir = _create_upload_dir()
        pdf_path = upload_dir / "artwork.pdf"
        pdf_path.write_bytes(pdf_bytes)

        sheet_path: Path | None = None
        if sheet_bytes is not None:
            sheet_path = upload_dir / "content_sheet.xlsx"
            sheet_path.write_bytes(sheet_bytes)

        session_id = graph.create_session(pdf_path, email_text, sheet_path=sheet_path)
    except HTTPException:
        if upload_dir is not None:
            shutil.rmtree(upload_dir, ignore_errors=True)
        raise
    except Exception as exc:  # noqa: BLE001 — never expose internal paths or stack traces
        if upload_dir is not None:
            shutil.rmtree(upload_dir, ignore_errors=True)
        log.exception("Failed to create session from uploaded files")
        raise HTTPException(status_code=500, detail="Could not create session.") from exc

    return {"session_id": session_id}


@router.post("/sample")
def create_sample_session() -> dict[str, str]:
    """Create a new Dancing Fish sample session via the LangGraph session interface."""
    try:
        session_id = graph.create_sample_session()
    except OSError as exc:
        log.exception("Failed to read bundled sample files")
        raise HTTPException(status_code=500, detail="Sample artwork files are unavailable.") from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to create sample session")
        raise HTTPException(status_code=500, detail="Could not create sample session.") from exc
    return {"session_id": session_id}


@router.get("/{session_id}/state")
def get_session_state(session_id: str) -> dict[str, Any]:
    """Return the session's current graph state with internal filesystem paths removed."""
    try:
        state = graph.get_state(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to load session state")
        raise HTTPException(status_code=500, detail="Could not load session state.") from exc
    return {k: v for k, v in state.items() if k not in _INTERNAL_STATE_KEYS}


@router.get("/{session_id}/elements")
def get_session_elements(session_id: str) -> dict[str, Any]:
    """Return extracted artwork elements, page sizes (PDF points), and warnings."""
    try:
        pdf_path = graph.get_pdf_path(session_id)
        state = graph.get_state(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to load session for artwork elements")
        raise HTTPException(status_code=500, detail="Could not load artwork elements.") from exc

    if "elements" in state and "page_sizes" in state:
        return {
            "elements": state["elements"],
            "page_sizes": state["page_sizes"],
            "warnings": state.get("warnings", []),
        }

    if not pdf_path.is_file():
        log.error("Artwork PDF missing for session %s", session_id)
        raise HTTPException(status_code=500, detail="Session artwork file is unavailable.")

    try:
        extraction = extract(pdf_path)
    except Exception as exc:  # noqa: BLE001 — never expose internal paths or stack traces
        log.exception("Failed to extract artwork elements for session %s", session_id)
        raise HTTPException(status_code=500, detail="Could not extract artwork elements.") from exc

    return {
        "elements": extraction["elements"],
        "page_sizes": extraction["page_sizes"],
        "warnings": extraction["warnings"],
    }


@router.get("/{session_id}/pages/{page_number}.png")
def get_session_page_png(
    session_id: str,
    page_number: int = PathParam(..., ge=1),
    dpi: int = Query(150, ge=36, le=300),
) -> FileResponse:
    """Render and return one 1-based artwork page as a cached PNG."""
    try:
        pdf_path = graph.get_pdf_path(session_id)
        state = graph.get_state(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to load session for page rendering")
        raise HTTPException(status_code=500, detail="Could not load artwork page.") from exc

    if not pdf_path.is_file():
        log.error("Artwork PDF missing for session %s", session_id)
        raise HTTPException(status_code=500, detail="Session artwork file is unavailable.")

    page_sizes = state.get("page_sizes")
    if isinstance(page_sizes, list) and len(page_sizes) > 0:
        page_count = len(page_sizes)
    else:
        try:
            extraction = extract(pdf_path)
            page_count = int(extraction["pages"])
        except Exception as exc:  # noqa: BLE001 — never expose internal paths or stack traces
            log.exception("Failed to read artwork page count for session %s", session_id)
            raise HTTPException(status_code=500, detail="Could not read artwork pages.") from exc

    if page_number > page_count:
        raise HTTPException(status_code=404, detail=f"Page {page_number} not found.")

    try:
        png_path = render_page(pdf_path, page_number, dpi=dpi)
    except Exception as exc:  # noqa: BLE001 — never expose internal paths or stack traces
        log.exception("Failed to render page %d for session %s", page_number, session_id)
        raise HTTPException(status_code=500, detail="Could not render artwork page.") from exc

    return FileResponse(png_path, media_type="image/png", filename=f"page-{page_number}.png")
