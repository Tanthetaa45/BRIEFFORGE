"""Designer-ready PDF (ReportLab): header, six-column table grouped by theme, Do-Not-Change list,
annotated page thumbnail with numbered callouts. Also XLSX (openpyxl) and CSV writers.

Owner: Somya. Contract: docs/CONTRACTS.md. Spec: section 10 (M10).
"""
from __future__ import annotations

from pathlib import Path


def brief_pdf(state: dict, pdf_path: Path, out: Path) -> Path:
    raise NotImplementedError


def brief_xlsx(state: dict, out: Path) -> Path:
    raise NotImplementedError


def brief_csv(state: dict, out: Path) -> Path:
    raise NotImplementedError
