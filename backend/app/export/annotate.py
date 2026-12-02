"""
WHAT THIS FILE IS FOR
  Draws numbered callouts (one per brief row) on the rendered artwork page, colour-coded with the
  same legend as the UI (green requested, blue implied, purple AI-suggested, red conflict, grey
  do-not-change).

WHERE IT SITS IN THE WORKFLOW
  routes/export.py (fmt=png) and export/pdf_brief.py (thumbnail) -> annotate(state, pdf, out) -> PNG
  Draws in PDF point space using PyMuPDF on an in-memory copy of the PDF, then rasterises at `dpi`.

ON THE FRONTEND
  The "Annotated artwork" download, and the numbered thumbnail inside the PDF brief.

Owner: Anirban. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import pymupdf

RGB = tuple[float, float, float]

# Legend colours from docs/CONTRACTS.md §7 (normalized 0..1 RGB for PyMuPDF).
_COLOUR_REQUESTED: RGB = (0.09, 0.64, 0.29)     # green
_COLOUR_IMPLIED: RGB = (0.15, 0.39, 0.92)       # blue
_COLOUR_AI: RGB = (0.58, 0.20, 0.92)            # purple
_COLOUR_CONFLICT: RGB = (0.86, 0.15, 0.15)      # red
_COLOUR_DNC: RGB = (0.42, 0.45, 0.50)           # grey
_WHITE: RGB = (1.0, 1.0, 1.0)
_DARK: RGB = (0.10, 0.12, 0.16)


def _row_colour(row: dict[str, Any], conflict_eids: set[str]) -> RGB:
    origin = str(row.get("origin", "implied"))
    if origin == "requested":
        return _COLOUR_REQUESTED
    if origin == "ai_suggested":
        return _COLOUR_AI
    if any(eid in conflict_eids for eid in row.get("element_ids", [])) or "conflict" in str(row.get("source", "")).lower():
        return _COLOUR_CONFLICT
    return _COLOUR_IMPLIED


def _draw_box(page: pymupdf.Page, bbox: dict[str, Any], colour: RGB, width: float = 2.0,
              fill_opacity: float = 0.08, dashes: str | None = None) -> None:
    rect = pymupdf.Rect(float(bbox["x0"]), float(bbox["y0"]), float(bbox["x1"]), float(bbox["y1"]))
    shape = page.new_shape()
    shape.draw_rect(rect)
    shape.finish(
        color=colour,
        fill=colour if fill_opacity > 0 else None,
        fill_opacity=fill_opacity,
        width=width,
        dashes=dashes,
    )
    shape.commit()


def _draw_badge(page: pymupdf.Page, label: str, x: float, y: float, colour: RGB) -> None:
    badge_w = max(18.0, 7.0 * len(label) + 8.0)
    badge_h = 14.0
    # Keep badges inside the visible page bounds.
    px = max(2.0, min(x, page.rect.width - badge_w - 2.0))
    py = max(2.0, min(y, page.rect.height - badge_h - 2.0))
    rect = pymupdf.Rect(px, py, px + badge_w, py + badge_h)

    shape = page.new_shape()
    shape.draw_rect(rect)
    shape.finish(color=_WHITE, fill=colour, width=0.8)
    shape.commit()

    page.insert_textbox(
        rect,
        label,
        fontsize=8.0,
        fontname="helv",
        color=_WHITE,
        align=pymupdf.TEXT_ALIGN_CENTER,
    )


def _draw_legend(page: pymupdf.Page) -> None:
    entries: list[tuple[str, RGB]] = [
        ("Requested", _COLOUR_REQUESTED),
        ("Implied", _COLOUR_IMPLIED),
        ("AI-suggested", _COLOUR_AI),
        ("Conflict", _COLOUR_CONFLICT),
        ("Do not change", _COLOUR_DNC),
    ]
    box_w = 112.0
    row_h = 15.0
    pad = 6.0
    box_h = pad * 2 + row_h * len(entries)
    x0 = max(6.0, page.rect.width - box_w - 10.0)
    y0 = 10.0
    panel = pymupdf.Rect(x0, y0, x0 + box_w, y0 + box_h)

    shape = page.new_shape()
    shape.draw_rect(panel)
    shape.finish(color=(0.78, 0.80, 0.84), fill=_WHITE, fill_opacity=0.92, width=1.0)
    shape.commit()

    for idx, (label, colour) in enumerate(entries):
        ry = y0 + pad + idx * row_h
        swatch = pymupdf.Rect(x0 + pad, ry + 2.5, x0 + pad + 9.0, ry + 11.5)
        s = page.new_shape()
        s.draw_rect(swatch)
        s.finish(color=colour, fill=colour, width=0.5)
        s.commit()
        page.insert_text(
            pymupdf.Point(x0 + pad + 14.0, ry + 10.0),
            label,
            fontsize=8.0,
            fontname="helv",
            color=_DARK,
        )


def annotate(state: dict[str, Any], pdf_path: Path, out: Path, dpi: int = 150, page_no: int = 1) -> Path:
    """Render page `page_no` with colour-coded boxes and numbered callouts for each brief row."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    elements_by_id: dict[str, dict[str, Any]] = {
        str(e["id"]): e for e in state.get("elements", []) if "id" in e and "bbox" in e
    }
    conflict_eids: set[str] = {
        str(eid)
        for c in state.get("conflicts", [])
        for eid in c.get("element_ids", [])
    }

    doc = pymupdf.open(pdf_path)
    try:
        if page_no < 1 or page_no > len(doc):
            raise IndexError(f"Page {page_no} out of range for {pdf_path}")
        page = doc[page_no - 1]

        # 1. Subtle grey outline for Do-Not-Change artwork elements (skip dieline marks to avoid clutter).
        active_row_eids = {
            str(eid)
            for r in state.get("rows", [])
            if r.get("status") != "rejected"
            for eid in r.get("element_ids", [])
        }
        for group in state.get("do_not_change", []):
            if "dieline" in str(group.get("group", "")).lower():
                continue
            for eid in group.get("element_ids", []):
                eid_str = str(eid)
                if eid_str in active_row_eids:
                    continue
                el = elements_by_id.get(eid_str)
                if el and int(el.get("page", 1)) == page_no:
                    _draw_box(page, el["bbox"], _COLOUR_DNC, width=0.9, fill_opacity=0.03, dashes="[3 2]")

        # 2. Highlight conflict elements in red.
        for eid_str in sorted(conflict_eids):
            el = elements_by_id.get(eid_str)
            if el and int(el.get("page", 1)) == page_no:
                _draw_box(page, el["bbox"], _COLOUR_CONFLICT, width=2.2, fill_opacity=0.06)

        # 3. Highlight every non-rejected brief row and place a numbered callout badge (R1, R2...).
        anchor_counts: dict[tuple[int, int], int] = defaultdict(int)
        for idx, row in enumerate(state.get("rows", []), start=1):
            if row.get("status") == "rejected":
                continue
            colour = _row_colour(row, conflict_eids)
            eids = [str(eid) for eid in row.get("element_ids", []) if str(eid) in elements_by_id]
            page_els = [elements_by_id[eid] for eid in eids if int(elements_by_id[eid].get("page", 1)) == page_no]
            if not page_els:
                continue
            for el in page_els:
                _draw_box(page, el["bbox"], colour, width=1.8, fill_opacity=0.08)

            primary = page_els[0]["bbox"]
            anchor_key = (round(float(primary["x0"]) / 10), round(float(primary["y0"]) / 10))
            slot = anchor_counts[anchor_key]
            anchor_counts[anchor_key] += 1

            label = str(row.get("id") or f"R{idx}")
            badge_x = float(primary["x0"]) + slot * 24.0
            badge_y = float(primary["y0"]) - 15.0
            if badge_y < 2.0:
                badge_y = float(primary["y1"]) + 2.0
            _draw_badge(page, label, badge_x, badge_y, colour)

        _draw_legend(page)
        page.get_pixmap(dpi=dpi).save(out)
    finally:
        doc.close()

    return out
