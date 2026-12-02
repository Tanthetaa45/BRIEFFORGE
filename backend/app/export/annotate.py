"""Draw numbered callouts (one per row) on the rendered page PNG; colours follow the UI legend.

Owner: Somya. Contract: docs/CONTRACTS.md. Spec: section 10 (M10).
"""
from __future__ import annotations

from pathlib import Path


def annotate(state: dict, pdf_path: Path, out: Path, dpi: int = 150) -> Path:
    raise NotImplementedError
