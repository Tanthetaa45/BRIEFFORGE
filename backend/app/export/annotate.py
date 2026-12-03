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
import tempfile
import zipfile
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
_DEFERRED_COLOR: tuple[float, float, float] = (0.55, 0.45, 0.25)  # muted amber-grey
_EDITED_COLOR: tuple[float, float, float] = (0.12, 0.36, 0.82)    # blue

_LEGEND_ITEMS: tuple[tuple[str, tuple[float, float, float]], ...] = (
    ("Accepted", _ORIGIN_COLORS["requested"]),
    ("Edited", _EDITED_COLOR),
    ("Rejected", _REJECTED_COLOR),
    ("Deferred", _DEFERRED_COLOR),
    ("Conflict", _CONFLICT_COLOR),
)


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
    if status == "deferred":
        return _DEFERRED_COLOR
    if status == "edited":
        return _EDITED_COLOR
    flags = row.get("flags") or []
    if eid in conflict_ids or (isinstance(flags, list) and "conflict" in flags):
        return _CONFLICT_COLOR
    origin = str(row.get("origin") or "")
    return _ORIGIN_COLORS.get(origin, _ORIGIN_COLORS["requested"])


def _draw_legend(page: pymupdf.Page, page_rect: pymupdf.Rect, *, final_version: int | None = None) -> None:
    """Draw a compact status legend inside the bottom-left page margin without overflowing."""
    margin = 8.0
    pill_h = 14.0
    if page_rect.width < 120 or page_rect.height < 40:
        return
    version_label = f"v{final_version}" if isinstance(final_version, int) and not isinstance(final_version, bool) and final_version >= 1 else ""
    base_w = 345.0 if version_label else 310.0
    legend_w = min(page_rect.width - 2 * margin, base_w)
    lx0 = page_rect.x0 + margin
    ly1 = page_rect.y1 - margin
    ly0 = max(page_rect.y0 + margin, ly1 - pill_h)
    bg = pymupdf.Rect(lx0, ly0, lx0 + legend_w, ly1)
    page.draw_rect(bg, color=(0.75, 0.78, 0.82), fill=(1.0, 1.0, 1.0), fill_opacity=0.88, width=0.6)

    cursor_x = lx0 + 6.0
    for name, color in _LEGEND_ITEMS:
        if cursor_x + 54.0 > bg.x1:
            break
        swatch = pymupdf.Rect(cursor_x, ly0 + 3.5, cursor_x + 7.0, ly0 + 10.5)
        page.draw_rect(swatch, color=color, fill=color, width=0.4)
        page.insert_text(
            pymupdf.Point(cursor_x + 10.0, ly1 - 3.5),
            name,
            fontsize=7.5,
            color=(0.12, 0.15, 0.20),
        )
        cursor_x += 58.0

    if version_label and cursor_x + 24.0 <= bg.x1:
        page.insert_text(
            pymupdf.Point(cursor_x + 4.0, ly1 - 3.5),
            f"Final {version_label}",
            fontsize=7.5,
            color=(0.25, 0.30, 0.38),
        )


def annotate(
    state: dict[str, Any],
    pdf_path: Path,
    out: Path,
    dpi: int = 150,
    page_number: int = 1,
) -> Path:
    """Render one 1-based page of pdf_path with colour-coded callouts for rows mapping to valid elements."""
    if isinstance(dpi, bool) or not isinstance(dpi, int) or not (_MIN_DPI <= dpi <= _MAX_DPI):
        raise ValueError(f"dpi must be an integer between {_MIN_DPI} and {_MAX_DPI}.")
    if isinstance(page_number, bool) or not isinstance(page_number, int) or page_number < 1:
        raise ValueError("page_number must be an integer >= 1.")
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
        if page_number > doc.page_count:
            raise ValueError(f"page_number {page_number} exceeds PDF page count ({doc.page_count}).")
        page = doc[page_number - 1]
        page_rect = page.rect

        annotated_any = False
        for row in rows:
            row_id = str(row.get("id") or "").strip()
            eids = row.get("element_ids")
            if not isinstance(eids, list) or not eids:
                continue
            status = str(row.get("status") or "")
            dashes = "[3 2] 0" if status in ("rejected", "deferred") else None

            for eid in eids:
                if not isinstance(eid, str):
                    continue
                elem = elements.get(eid)
                if elem is None or int(elem.get("page", 1)) != page_number:
                    continue
                rect = _valid_rect(elem.get("bbox"), page_rect)
                if rect is None:
                    continue

                annotated_any = True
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

                badge_text = f"{row_id} ({eid})" if row_id else eid
                if badge_text:
                    badge_h = 13.0
                    badge_w = max(24.0, len(badge_text) * 5.2 + 8.0)
                    bx0 = min(max(page_rect.x0, box.x0), max(page_rect.x0, page_rect.x1 - badge_w))
                    by0 = box.y0 - badge_h - 1.0
                    if by0 < page_rect.y0:
                        by0 = min(box.y1 + 1.0, max(page_rect.y0, page_rect.y1 - badge_h))
                    badge = pymupdf.Rect(bx0, by0, bx0 + badge_w, by0 + badge_h)
                    page.draw_rect(badge, color=color, fill=color, width=0.5)
                    page.insert_text(
                        pymupdf.Point(badge.x0 + 4.0, badge.y1 - 3.0),
                        badge_text,
                        fontsize=8.0,
                        color=(1.0, 1.0, 1.0),
                    )

        if annotated_any:
            raw_ver = state.get("final_version")
            ver_int = raw_ver if isinstance(raw_ver, int) and not isinstance(raw_ver, bool) and raw_ver >= 1 else None
            _draw_legend(page, page_rect, final_version=ver_int)

        pix = page.get_pixmap(dpi=dpi)
        pix.save(out)

    return out


def annotate_all_pages(state: dict[str, Any], pdf_path: Path, out_zip: Path, dpi: int = 150) -> Path:
    """Render every page of a multi-page artwork PDF into a ZIP archive (`page-1.png`, ...)."""
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Artwork PDF not found: {pdf_path.name}")
    with pymupdf.open(pdf_path) as doc:
        page_count = doc.page_count
    if page_count < 1:
        raise ValueError("Artwork PDF contains no pages.")

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            raw_ver = state.get("final_version")
            if isinstance(raw_ver, int) and not isinstance(raw_ver, bool) and raw_ver >= 1:
                sid = str(state.get("session_id") or "")
                zf.comment = f"BriefForge Revision Brief — Session {sid} v{raw_ver}".encode("utf-8")
            for pno in range(1, page_count + 1):
                page_png = tmp / f"page-{pno}.png"
                annotate(state, pdf_path, page_png, dpi=dpi, page_number=pno)
                zf.write(page_png, arcname=f"page-{pno}.png")
    return out_zip
