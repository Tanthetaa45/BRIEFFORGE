"""
WHAT THIS FILE IS FOR
  Writes the brief as files for people outside the app: a designer-ready PDF (header, six-column
  table grouped by theme, Do-Not-Change list, annotated page thumbnail), plus XLSX and CSV for
  tracking. Input is the plain state dict, so it works on any session state.

WHERE IT SITS IN THE WORKFLOW
  routes/export.py -> brief_pdf / brief_xlsx / brief_csv(state) -> file in data/sessions/<id>/

ON THE FRONTEND
  What the designer actually receives after "Download PDF / XLSX / CSV" in Step 4.

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import csv
import tempfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Flowable, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .annotate import annotate

BRIEF_COLUMNS: tuple[str, ...] = (
    "ID",
    "Theme",
    "Element",
    "Current Value",
    "New Value",
    "Location",
    "Reason",
    "Source",
    "Origin",
    "Status",
    "Confidence",
    "Flags",
    "Element IDs",
)

DNC_COLUMNS: tuple[str, ...] = (
    "Group",
    "Items",
    "Element IDs",
    "Note",
)

_HEADER_FILL = PatternFill(start_color="1F2937", end_color="1F2937", fill_type="solid")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_WRAP_TOP = Alignment(vertical="top", wrap_text=True)

_STATUS_FILLS: dict[str, PatternFill] = {
    "accepted": PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
    "edited": PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid"),
    "rejected": PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
    "deferred": PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid"),
}


def _row_values(row: dict[str, Any]) -> list[str]:
    conf = row.get("confidence")
    conf_str = f"{float(conf):.2f}" if isinstance(conf, (int, float)) else ""
    flags_raw = row.get("flags") or []
    flags_str = ", ".join(str(f) for f in flags_raw) if isinstance(flags_raw, list) else str(flags_raw)
    eids_raw = row.get("element_ids") or []
    eids_str = ", ".join(str(e) for e in eids_raw) if isinstance(eids_raw, list) else str(eids_raw)
    return [
        str(row.get("id") or ""),
        str(row.get("theme") or ""),
        str(row.get("element") or ""),
        str(row.get("current_value") or ""),
        str(row.get("new_value") or ""),
        str(row.get("location") or ""),
        str(row.get("reason") or ""),
        str(row.get("source") or ""),
        str(row.get("origin") or ""),
        str(row.get("status") or ""),
        conf_str,
        flags_str,
        eids_str,
    ]


def _dnc_values(group: dict[str, Any]) -> list[str]:
    items_raw = group.get("items") or []
    items_str = "; ".join(str(i) for i in items_raw) if isinstance(items_raw, list) else str(items_raw)
    eids_raw = group.get("element_ids") or []
    eids_str = ", ".join(str(e) for e in eids_raw) if isinstance(eids_raw, list) else str(eids_raw)
    return [
        str(group.get("group") or ""),
        items_str,
        eids_str,
        str(group.get("note") or ""),
    ]


def _style_sheet(ws: Worksheet, widths: tuple[int, ...], *, status_col: int | None = None) -> None:
    ws.freeze_panes = "A2"
    if ws.max_row >= 1 and ws.max_column >= 1:
        ws.auto_filter.ref = ws.dimensions
    for cell in ws[1]:
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for row in ws.iter_rows(min_row=2):
        for col_idx, cell in enumerate(row, start=1):
            cell.alignment = _WRAP_TOP
            if status_col is not None and col_idx == status_col:
                fill = _STATUS_FILLS.get(str(cell.value or "").strip().lower())
                if fill is not None:
                    cell.fill = fill
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def _pdf_cell(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def _status_meta(row: dict[str, Any]) -> str:
    parts: list[str] = []
    status = str(row.get("status") or "")
    if status:
        parts.append(status)
    origin = str(row.get("origin") or "")
    if origin:
        parts.append(f"({origin})")
    conf = row.get("confidence")
    if isinstance(conf, (int, float)):
        parts.append(f"conf {float(conf):.2f}")
    flags_raw = row.get("flags") or []
    if isinstance(flags_raw, list) and flags_raw:
        parts.append("[" + ", ".join(str(f) for f in flags_raw) + "]")
    return " ".join(parts)


def brief_pdf(state: dict[str, Any], pdf_path: Path, out: Path) -> Path:
    """Write a designer-ready revision brief PDF with change table, Do-Not-Change list, and preview."""
    out.parent.mkdir(parents=True, exist_ok=True)
    page_w, page_h = landscape(A4)
    margin = 0.45 * inch
    usable_w = page_w - 2 * margin

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "BriefTitle",
        parent=styles["Heading1"],
        fontSize=15,
        leading=19,
        textColor=colors.HexColor("#111827"),
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "BriefMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#4B5563"),
        spaceAfter=10,
    )
    section_style = ParagraphStyle(
        "BriefSection",
        parent=styles["Heading2"],
        fontSize=11,
        leading=14,
        textColor=colors.HexColor("#1F2937"),
        spaceBefore=10,
        spaceAfter=6,
    )
    cell_style = ParagraphStyle(
        "BriefCell",
        parent=styles["Normal"],
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor("#111827"),
        wordWrap="CJK",
    )
    header_style = ParagraphStyle(
        "BriefHeader",
        parent=cell_style,
        fontName="Helvetica-Bold",
        textColor=colors.white,
    )

    rows = [r for r in (state.get("rows") or []) if isinstance(r, dict)]
    dnc_groups = [g for g in (state.get("do_not_change") or []) if isinstance(g, dict)]

    session_id = str(state.get("session_id") or "—")
    status = str(state.get("status") or "—")
    version = state.get("final_version")
    finalized_at = state.get("finalized_at")
    version_part = f" · Version: v{version}" if version else ""
    finalized_part = f" · Finalized: {finalized_at}" if finalized_at else ""

    accepted_n = sum(1 for r in rows if r.get("status") == "accepted")
    edited_n = sum(1 for r in rows if r.get("status") == "edited")
    rejected_n = sum(1 for r in rows if r.get("status") == "rejected")
    deferred_n = sum(1 for r in rows if r.get("status") == "deferred")

    meta_line = (
        f"Session: {session_id} · Status: {status}{version_part}{finalized_part}"
        f" · Total Changes: {len(rows)} (Accepted: {accepted_n}, Edited: {edited_n}, "
        f"Rejected: {rejected_n}, Deferred: {deferred_n}) · Do-Not-Change groups: {len(dnc_groups)}"
    )

    story: list[Flowable] = [
        Paragraph("BriefForge — Artwork Revision Brief", title_style),
        Paragraph(escape(meta_line), meta_style),
    ]
    if deferred_n > 0:
        story.append(
            Paragraph(
                "Note: Deferred rows are decided for finalization readiness but are not approved changes.",
                meta_style,
            )
        )
    story.append(Paragraph("Change Brief", section_style))

    if rows:
        pdf_headers = (
            "ID",
            "Theme",
            "Element",
            "Current Value",
            "New Value",
            "Location / Refs",
            "Reason",
            "Source",
            "Status / Meta",
        )
        table_data: list[list[Paragraph]] = [[_pdf_cell(h, header_style) for h in pdf_headers]]
        for r in rows:
            eids_raw = r.get("element_ids") or []
            eids_text = ", ".join(str(e) for e in eids_raw) if isinstance(eids_raw, list) and eids_raw else ""
            loc_text = str(r.get("location") or "")
            loc_display = f"{loc_text}\n[{eids_text}]" if eids_text else loc_text
            table_data.append(
                [
                    _pdf_cell(str(r.get("id") or ""), cell_style),
                    _pdf_cell(str(r.get("theme") or ""), cell_style),
                    _pdf_cell(str(r.get("element") or ""), cell_style),
                    _pdf_cell(str(r.get("current_value") or ""), cell_style),
                    _pdf_cell(str(r.get("new_value") or ""), cell_style),
                    _pdf_cell(loc_display, cell_style),
                    _pdf_cell(str(r.get("reason") or ""), cell_style),
                    _pdf_cell(str(r.get("source") or ""), cell_style),
                    _pdf_cell(_status_meta(r), cell_style),
                ]
            )
        col_weights = (0.04, 0.07, 0.11, 0.14, 0.15, 0.10, 0.16, 0.12, 0.11)
        col_widths = [usable_w * w for w in col_weights]
        table = Table(table_data, colWidths=col_widths, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F2937")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F9FAFB")]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(table)
    else:
        story.append(Paragraph("No change rows recorded.", meta_style))

    story.append(Spacer(1, 10))
    story.append(Paragraph("Do Not Change", section_style))

    if dnc_groups:
        dnc_data: list[list[Paragraph]] = [[_pdf_cell(h, header_style) for h in DNC_COLUMNS]]
        for g in dnc_groups:
            vals = _dnc_values(g)
            dnc_data.append([_pdf_cell(v, cell_style) for v in vals])
        dnc_widths = [usable_w * w for w in (0.18, 0.38, 0.16, 0.28)]
        dnc_table = Table(dnc_data, colWidths=dnc_widths, repeatRows=1)
        dnc_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#374151")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F9FAFB")]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(dnc_table)
    else:
        story.append(Paragraph("No Do-Not-Change groups recorded.", meta_style))

    doc = SimpleDocTemplate(
        str(out),
        pagesize=landscape(A4),
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title=f"BriefForge Revision Brief — {session_id}{version_part}",
    )

    def _draw_page_footer(canvas: Any, doc_obj: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#6B7280"))
        footer_left = f"BriefForge Revision Brief · Session {session_id}{version_part}"
        canvas.drawString(margin, 0.25 * inch, footer_left)
        canvas.drawRightString(page_w - margin, 0.25 * inch, f"Page {doc_obj.page}")
        canvas.restoreState()

    with tempfile.TemporaryDirectory() as tmpdir:
        if pdf_path.is_file():
            try:
                thumb_path = Path(tmpdir) / "annotated_preview.png"
                annotate(state, pdf_path, thumb_path, dpi=72)
                img = Image(str(thumb_path))
                max_w = usable_w
                max_h = page_h - 2 * margin - 40
                scale = min(max_w / img.drawWidth, max_h / img.drawHeight, 1.0)
                img.drawWidth *= scale
                img.drawHeight *= scale
                story.append(PageBreak())
                story.append(Paragraph("Annotated Artwork Reference (Page 1)", section_style))
                story.append(img)
            except Exception:  # noqa: BLE001 — preview is best-effort; never fail brief PDF
                pass
        doc.build(story, onFirstPage=_draw_page_footer, onLaterPages=_draw_page_footer)

    return out


def brief_xlsx(state: dict[str, Any], out: Path) -> Path:
    """Write the revision brief and Do-Not-Change groups to a formatted XLSX workbook."""
    out.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    session_id = str(state.get("session_id") or "")
    version = state.get("final_version")
    finalized_at = state.get("finalized_at")
    version_part = f" v{version}" if isinstance(version, int) and not isinstance(version, bool) and version >= 1 else ""
    wb.properties.title = f"BriefForge Revision Brief{version_part}".strip()
    wb.properties.subject = f"Session {session_id}{version_part}".strip()
    desc_parts = [p for p in (
        f"session_id={session_id}" if session_id else "",
        f"final_version=v{version}" if version_part else "",
        f"finalized_at={finalized_at}" if finalized_at else "",
    ) if p]
    if desc_parts:
        wb.properties.description = "; ".join(desc_parts)

    ws_brief = wb.active
    if ws_brief is None:
        ws_brief = wb.create_sheet(title="Change Brief")
    else:
        ws_brief.title = "Change Brief"

    ws_brief.append(list(BRIEF_COLUMNS))
    for row in state.get("rows") or []:
        if isinstance(row, dict):
            ws_brief.append(_row_values(row))
    status_col_idx = BRIEF_COLUMNS.index("Status") + 1
    _style_sheet(
        ws_brief,
        (8, 12, 24, 30, 30, 22, 34, 26, 14, 12, 12, 20, 16),
        status_col=status_col_idx,
    )

    ws_dnc = wb.create_sheet(title="Do Not Change")
    ws_dnc.append(list(DNC_COLUMNS))
    for group in state.get("do_not_change") or []:
        if isinstance(group, dict):
            ws_dnc.append(_dnc_values(group))
    _style_sheet(ws_dnc, (26, 48, 22, 42))

    wb.save(out)
    return out


def brief_csv(state: dict[str, Any], out: Path) -> Path:
    """Write the revision brief and Do-Not-Change section to a UTF-8 CSV file."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(BRIEF_COLUMNS)
        for row in state.get("rows") or []:
            if isinstance(row, dict):
                writer.writerow(_row_values(row))

        writer.writerow([])
        writer.writerow(["DO NOT CHANGE"])
        writer.writerow(DNC_COLUMNS)
        for group in state.get("do_not_change") or []:
            if isinstance(group, dict):
                writer.writerow(_dnc_values(group))

        version = state.get("final_version")
        if isinstance(version, int) and not isinstance(version, bool) and version >= 1:
            writer.writerow([])
            writer.writerow(["BRIEF METADATA"])
            writer.writerow(["Session ID", "Final Version", "Finalized At"])
            writer.writerow(
                [
                    str(state.get("session_id") or ""),
                    f"v{version}",
                    str(state.get("finalized_at") or ""),
                ]
            )
    return out
