"""
WHAT THIS FILE IS FOR
  HTTP endpoint that downloads the finalised brief: GET /sessions/{id}/export?fmt=pdf|xlsx|csv|png.
  Strictly reads from the persisted immutable `final_snapshot` (never mutable live review state)
  and delegates to export/pdf_brief.py and export/annotate.py.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.get_state / graph.get_pdf_path
                                    -> export/pdf_brief.py or export/annotate.py -> FileResponse

ON THE FRONTEND
  Step 4 "Export": the four download buttons (PDF, XLSX, CSV, Annotated PNG).

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import copy
import logging
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Literal

import pymupdf
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from .. import graph
from ..export.annotate import annotate, annotate_all_pages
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


def _build_snapshot_export_state(session_id: str, state: dict[str, Any]) -> dict[str, Any]:
    """Build a read-only export state strictly from persisted `final_snapshot`.
    Never falls back to mutable live `rows`, `do_not_change`, or `final_version`."""
    snapshot = state.get("final_snapshot")
    if (
        not isinstance(snapshot, dict)
        or not isinstance(snapshot.get("rows"), list)
        or not isinstance(snapshot.get("do_not_change"), list)
        or not all(isinstance(r, dict) for r in snapshot["rows"])
        or not all(isinstance(g, dict) for g in snapshot["do_not_change"])
    ):
        raise HTTPException(
            status_code=409,
            detail="Finalized snapshot is unavailable for this session.",
        )

    raw_version = snapshot.get("final_version")
    if isinstance(raw_version, bool) or not isinstance(raw_version, int) or raw_version < 1:
        raise HTTPException(
            status_code=409,
            detail="Finalized snapshot is unavailable for this session.",
        )

    return {
        "session_id": session_id,
        "status": "final",
        "final_version": raw_version,
        "finalized_at": snapshot.get("finalized_at"),
        "rows": copy.deepcopy(snapshot["rows"]),
        "do_not_change": copy.deepcopy(snapshot["do_not_change"]),
        # Extracted artwork elements are read-only coordinate references for callout placement.
        "elements": copy.deepcopy(state.get("elements") or []),
    }


def _pdf_page_count(pdf_path: Path) -> int:
    with pymupdf.open(pdf_path) as doc:
        return doc.page_count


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

    export_state = _build_snapshot_export_state(session_id, state)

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

    safe_sid = _safe_filename_id(session_id)
    filename_tpl, media_type = _FORMAT_META[fmt]
    filename = filename_tpl.format(sid=safe_sid)
    export_dir = _make_export_dir()

    try:
        if fmt == "csv":
            out_path = export_dir / filename
            generated = brief_csv(export_state, out_path)
        elif fmt == "xlsx":
            out_path = export_dir / filename
            generated = brief_xlsx(export_state, out_path)
        elif fmt == "pdf":
            assert pdf_path is not None
            out_path = export_dir / filename
            generated = brief_pdf(export_state, pdf_path, out_path)
        else:
            assert pdf_path is not None
            if _pdf_page_count(pdf_path) > 1:
                filename = f"briefforge-annotated-{safe_sid}.zip"
                media_type = "application/zip"
                out_path = export_dir / filename
                generated = annotate_all_pages(export_state, pdf_path, out_path, dpi=150)
            else:
                out_path = export_dir / filename
                generated = annotate(export_state, pdf_path, out_path, dpi=150, page_number=1)
    except Exception as exc:  # noqa: BLE001 — never expose internal paths or stack traces
        shutil.rmtree(export_dir, ignore_errors=True)
        log.exception("Failed to generate %s export for session %s", fmt, session_id)
        raise HTTPException(status_code=500, detail="Could not generate export.") from exc

    return FileResponse(
        generated,
        media_type=media_type,
        filename=filename,
        headers={"X-BriefForge-Final-Version": str(export_state["final_version"])},
        background=BackgroundTask(shutil.rmtree, export_dir, True),
    )
