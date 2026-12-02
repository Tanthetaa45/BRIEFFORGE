"""
WHAT THIS FILE IS FOR
  HTTP endpoint that downloads the brief in four formats:
  GET /sessions/{id}/export?fmt=pdf|xlsx|csv|png.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.get_state -> export/pdf_brief.py or export/annotate.py -> file

ON THE FRONTEND
  Step 4 "Export": the four download buttons.

Owner: Anirban. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from .. import config, db, graph
from ..export.annotate import annotate
from ..export.pdf_brief import brief_csv, brief_pdf, brief_xlsx

router = APIRouter(prefix="/sessions", tags=["export"])

_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
    "png": "image/png",
}


@router.get("/{session_id}/export")
def export_brief(
    session_id: str,
    fmt: str = Query("pdf"),
) -> FileResponse:
    """Export the session brief as PDF, XLSX, CSV, or an annotated artwork PNG."""
    fmt_clean = fmt.strip().lower()
    if fmt_clean not in _MEDIA_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported export format '{fmt}'. Choose one of: pdf, xlsx, csv, png.",
        )

    try:
        session = db.get_session(session_id)
        state: dict[str, Any] = dict(graph.get_state(session_id))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.") from exc

    export_dir = config.SESSIONS_DIR / session_id / "exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = Path(session["pdf_path"])

    if fmt_clean in ("pdf", "png") and not pdf_path.exists():
        raise HTTPException(status_code=404, detail="Artwork PDF file not found on disk.")

    if fmt_clean == "pdf":
        out_path = brief_pdf(state, pdf_path, export_dir / f"briefforge_{session_id}.pdf")
    elif fmt_clean == "xlsx":
        out_path = brief_xlsx(state, export_dir / f"briefforge_{session_id}.xlsx")
    elif fmt_clean == "csv":
        out_path = brief_csv(state, export_dir / f"briefforge_{session_id}.csv")
    else:
        out_path = annotate(state, pdf_path, export_dir / f"briefforge_{session_id}_annotated.png")

    return FileResponse(
        out_path,
        media_type=_MEDIA_TYPES[fmt_clean],
        filename=out_path.name,
    )
