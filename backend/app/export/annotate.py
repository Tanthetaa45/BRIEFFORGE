"""
WHAT THIS FILE IS FOR
  Draws numbered callouts (one per brief row) on the rendered artwork page, colour-coded with the
  same legend as the UI (green requested, blue implied, purple AI-suggested, red conflict, grey
  rejected/do-not-change).

WHERE IT SITS IN THE WORKFLOW
  routes/export.py (fmt=png) and export/pdf_brief.py (thumbnail) -> annotate(state, pdf, out) -> PNG
  Uses element bboxes in PDF points (top-left origin) directly on an in-memory PyMuPDF page copy.

ON THE FRONTEND
  The "Annotated artwork" download, and the numbered thumbnail inside the PDF brief.

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf

from ..pipeline.extract import extract

_MIN_DPI = 36
_MAX_DPI = 300

# RGB tuples in 0..1 matching docs/CONTRACTS.md §7 highlight legend.
_ORIGIN_COLORS: dict[str, tuple[float, float, float]] = {
    "requested": (0.13, 0.55, 0.25),      # green
    "implied": (0.15, 0.39, 0.85),        # blue
    "ai_suggested": (0.55, 0.22, 0.78),   # purple
    "from_answer": (0.06, 0.48, 0.58),    # teal-blue
    "manual": (0.80, 0.48, 0.05),         # amber
}
_CONFLICT_COLOR: tuple[float, float, float] = (0.82, 0.16, 0.16)  # red
_REJECTED_COLOR: tuple[float, float, float] = (0.45, 0.45, 0.45)  # grey


def _elements_index(state: dict[str, Any], pdf_path: Path) -> dict[str, dict[str, Any]]:
    """Map element_id -> element dict from state (or cached extraction if absent)."""
    raw_elements = state.get("elements")
    if not isinstance(raw_elements, list) or not raw_elements:
        raw_elements = extract(pdf_path).get("elements", [])
    index: dict[str, dict[str, Any]] = {}
    for elem in raw_elements:
        if isinstance(elem, dict) and isinstance(elem.get("id"), str) and isinstance(elem.get("bbox"), dict):
            index[elem["id"]] = elem
    return index


def _conflict_element_ids(state: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for conflict in state.get("conflicts") or []:
        if isinstance(conflict, dict):
            for eid in conflict.get("element_ids") or []:
                if isinstance(eid, str):
                    ids.add(eid)
    return ids


def _valid_rect(bbox: Any, page_rect: pymupdf.Rect) -> pymupdf.Rect | None:
    if not isinstance(bbox, dict):
        return None
    try:
        x0 = float(bbox["x0"])
        y0 = float(bbox["y0"])
        x1 = float(bbox["x1"])
        y1 = float(bbox["y1"])
    except (KeyError, TypeError, ValueError):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    rect = pymupdf.Rect(x0, y0, x1, y1) & page_rect
    if rect.is_empty or rect.width <= 0 or rect.height <= 0:
        return None
    return rect


def _row_color(row: dict[str, Any], eid: str, conflict_ids: set[str]) -> tuple[float, float, float]:
    status = str(row.get("status") or "")
    if status == "rejected":
        return _REJECTED_COLOR
    if eid in conflict_ids:
        return _CONFLICT_COLOR
    origin = str(row.get("origin") or "")
    return _ORIGIN_COLORS.get(origin, _ORIGIN_COLORS["requested"])


def annotate(state: dict[str, Any], pdf_path: Path, out: Path, dpi: int = 150) -> Path:
    """Render page 1 of pdf_path with colour-coded callouts for rows that map to valid elements."""
    if isinstance(dpi, bool) or not isinstance(dpi, int) or not (_MIN_DPI <= dpi <= _MAX_DPI):
        raise ValueError(f"dpi must be an integer between {_MIN_DPI} and {_MAX_DPI}.")
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Artwork PDF not found: {pdf_path.name}")

    rows = [r for r in (state.get("rows") or []) if isinstance(r, dict)]
    has_targets = any(isinstance(r.get("element_ids"), list) and r.get("element_ids") for r in rows)
    elements = _elements_index(state, pdf_path) if has_targets else {}
    conflict_ids = _conflict_element_ids(state) if has_targets else set()

    out.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(pdf_path) as doc:
        if doc.page_count < 1:
            raise ValueError("Artwork PDF contains no pages.")
        page = doc[0]
        page_rect = page.rect

        for row in rows:
            label = str(row.get("id") or "").strip()
            eids = row.get("element_ids")
            if not isinstance(eids, list) or not eids:
                continue
            status = str(row.get("status") or "")
            dashes = "[3 2] 0" if status in ("rejected", "deferred") else None

            for eid in eids:
                if not isinstance(eid, str):
                    continue
                elem = elements.get(eid)
                if elem is None or int(elem.get("page", 1)) != 1:
                    continue
                rect = _valid_rect(elem.get("bbox"), page_rect)
                if rect is None:
                    continue

                color = _row_color(row, eid, conflict_ids)
                pad = 2.0
                box = pymupdf.Rect(
                    max(page_rect.x0, rect.x0 - pad),
                    max(page_rect.y0, rect.y0 - pad),
                    min(page_rect.x1, rect.x1 + pad),
                    min(page_rect.y1, rect.y1 + pad),
                )
                page.draw_rect(
                    box,
                    color=color,
                    fill=color,
                    fill_opacity=0.12,
                    width=2.0,
                    dashes=dashes,
                )

                if label:
                    badge_h = 13.0
                    badge_w = max(20.0, len(label) * 6.5 + 8.0)
                    bx0 = min(max(page_rect.x0, box.x0), max(page_rect.x0, page_rect.x1 - badge_w))
                    by0 = box.y0 - badge_h - 1.0
                    if by0 < page_rect.y0:
                        by0 = min(box.y1 + 1.0, max(page_rect.y0, page_rect.y1 - badge_h))
                    badge = pymupdf.Rect(bx0, by0, bx0 + badge_w, by0 + badge_h)
                    page.draw_rect(badge, color=color, fill=color, width=0.5)
                    page.insert_text(
                        pymupdf.Point(badge.x0 + 4.0, badge.y1 - 3.0),
                        label,
                        fontsize=8.5,
                        color=(1.0, 1.0, 1.0),
                    )

        pix = page.get_pixmap(dpi=dpi)
        pix.save(out)

    return out
