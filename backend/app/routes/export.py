"""
WHAT THIS FILE IS FOR
  HTTP endpoint that downloads the finalised brief: GET /sessions/{id}/export?fmt=pdf|xlsx|csv|png.
  Delegates directly to export/pdf_brief.py and export/annotate.py using finalized graph state.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.get_state / graph.get_pdf_path
                                    -> export/pdf_brief.py or export/annotate.py -> FileResponse

ON THE FRONTEND
  Step 4 "Export": the four download buttons (PDF, XLSX, CSV, Annotated PNG).

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import logging
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from .. import graph
from ..export.annotate import annotate
from ..export.pdf_brief import brief_csv, brief_pdf, brief_xlsx

log = logging.getLogger("briefforge.routes.export")

router = APIRouter(prefix="/sessions", tags=["export"])

ExportFormat = Literal["pdf", "xlsx", "csv", "png"]

_FORMAT_META: dict[ExportFormat, tuple[str, str]] = {
    "pdf": ("briefforge-brief-{sid}.pdf", "application/pdf"),
    "xlsx": (
        "briefforge-brief-{sid}.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
    "csv": ("briefforge-brief-{sid}.csv", "text/csv"),
    "png": ("briefforge-annotated-{sid}.png", "image/png"),
}


def _safe_filename_id(session_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", session_id)
    return cleaned or "session"


def _make_export_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="briefforge_export_"))


@router.get("/{session_id}/export")
def export_session(
    session_id: str,
    fmt: ExportFormat = Query(...),
) -> FileResponse:
    """Generate and return a downloadable export of a finalized revision brief."""
    try:
        state: dict[str, Any] = dict(graph.get_state(session_id))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
    except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
        log.exception("Failed to load session %s for export", session_id)
        raise HTTPException(status_code=500, detail="Could not load session for export.") from exc

    if state.get("status") != "final":
        raise HTTPException(status_code=409, detail="Session must be finalized before exporting.")

    pdf_path: Path | None = None
    if fmt in ("pdf", "png"):
        try:
            pdf_path = graph.get_pdf_path(session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc
        except Exception as exc:  # noqa: BLE001 — never expose internal stack traces to the UI
            log.exception("Failed to resolve artwork PDF for session %s", session_id)
            raise HTTPException(status_code=500, detail="Could not resolve session artwork.") from exc
        if not pdf_path.is_file():
            log.error("Artwork PDF missing for session %s during %s export", session_id, fmt)
            raise HTTPException(status_code=500, detail="Session artwork file is unavailable.")

    filename_tpl, media_type = _FORMAT_META[fmt]
    filename = filename_tpl.format(sid=_safe_filename_id(session_id))
    export_dir = _make_export_dir()
    out_path = export_dir / filename

    try:
        if fmt == "csv":
            generated = brief_csv(state, out_path)
        elif fmt == "xlsx":
            generated = brief_xlsx(state, out_path)
        elif fmt == "pdf":
            assert pdf_path is not None
            generated = brief_pdf(state, pdf_path, out_path)
        else:
            assert pdf_path is not None
            generated = annotate(state, pdf_path, out_path, dpi=150)
    except Exception as exc:  # noqa: BLE001 — never expose internal paths or stack traces
        shutil.rmtree(export_dir, ignore_errors=True)
        log.exception("Failed to generate %s export for session %s", fmt, session_id)
        raise HTTPException(status_code=500, detail="Could not generate export.") from exc

    return FileResponse(
        generated,
        media_type=media_type,
        filename=filename,
        background=BackgroundTask(shutil.rmtree, export_dir, True),
    )
