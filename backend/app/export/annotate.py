"""
WHAT THIS FILE IS FOR
  Draws numbered callouts (one per brief row) on the rendered artwork page, colour-coded with the
  same legend as the UI (green requested, blue implied, purple AI-suggested, red conflict).
  STUB: signature only; implementation is Somya's task 3.

WHERE IT SITS IN THE WORKFLOW
  routes/export.py (fmt=png) and export/pdf_brief.py (thumbnail) -> annotate(state, pdf) -> PNG
  uses extract.render_page for the base image and element bboxes for callout positions.

ON THE FRONTEND
  The "Annotated artwork" download, and the numbered thumbnail inside the PDF brief.

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from pathlib import Path


def annotate(state: dict, pdf_path: Path, out: Path, dpi: int = 150) -> Path:
    raise NotImplementedError
