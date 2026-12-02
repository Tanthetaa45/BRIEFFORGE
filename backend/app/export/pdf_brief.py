"""
WHAT THIS FILE IS FOR
  Writes the brief as files for people outside the app: a designer-ready PDF (header, six-column
  table grouped by theme, Do-Not-Change list, annotated page thumbnail), plus XLSX and CSV for
  tracking. Input is the plain state dict, so it works on the fixture before the graph exists.
  STUB: signatures only; implementation is Somya's task 3.

WHERE IT SITS IN THE WORKFLOW
  routes/export.py -> brief_pdf / brief_xlsx / brief_csv(state) -> file in data/sessions/<id>/

ON THE FRONTEND
  What the designer actually receives after "Download PDF" in Step 4.

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from pathlib import Path


def brief_pdf(state: dict, pdf_path: Path, out: Path) -> Path:
    raise NotImplementedError


def brief_xlsx(state: dict, out: Path) -> Path:
    raise NotImplementedError


def brief_csv(state: dict, out: Path) -> Path:
    raise NotImplementedError
