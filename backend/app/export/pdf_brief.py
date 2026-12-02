"""
WHAT THIS FILE IS FOR
  Writes the brief as files for people outside the app: a designer-ready PDF (header, six-column
  table grouped by theme, Do-Not-Change list, annotated page thumbnail), plus XLSX and CSV for
  tracking. Input is the plain state dict, so it works on any finalized or in-review session.

WHERE IT SITS IN THE WORKFLOW
  routes/export.py -> brief_pdf / brief_xlsx / brief_csv(state, ...) -> file in data/sessions/<id>/

ON THE FRONTEND
  What the designer actually receives after clicking Download PDF / XLSX / CSV in Step 4.

Owner: Anirban. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import csv
import tempfile
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .annotate import annotate

_THEME_ORDER = ("weight", "recipe", "copy", "barcode", "other")
_THEME_LABELS = {
    "weight": "Weight & Servings",
    "recipe": "Recipe, Ingredients & Claims",
    "copy": "Marketing Copy & Taglines",
    "barcode": "Barcode & GS1",
    "other": "Other Changes",
}


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    safe = escape(str(text if text is not None else "")).replace("\n", "<br/>")
    return Paragraph(safe, style)


def _group_rows_by_theme(rows: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("theme") or "other")].append(row)
    ordered_keys = [k for k in _THEME_ORDER if k in grouped] + [
        k for k in grouped if k not in _THEME_ORDER
    ]
    return [(k, grouped[k]) for k in ordered_keys]


def brief_pdf(state: dict[str, Any], pdf_path: Path, out: Path) -> Path:
    """Generate a designer-ready landscape PDF brief with 6 columns, Do-Not-Change list, and annotated artwork."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    pdf_path = Path(pdf_path)

    page_size = landscape(A4)
    margin = 14 * mm
    usable_w = page_size[0] - 2 * margin
    usable_h = page_size[1] - 2 * margin

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "BriefTitle", parent=styles["Heading1"], fontSize=16, leading=20, textColor=colors.HexColor("#111827"), spaceAfter=4
    )
    meta_style = ParagraphStyle(
        "BriefMeta", parent=styles["Normal"], fontSize=8.5, leading=11, textColor=colors.HexColor("#4B5563"), spaceAfter=6
    )
    section_style = ParagraphStyle(
        "BriefSection", parent=styles["Heading2"], fontSize=11, leading=14, textColor=colors.HexColor("#1F2937"),
        spaceBefore=8, spaceAfter=4,
    )
    th_style = ParagraphStyle(
        "BriefTH", parent=styles["Normal"], fontSize=8, leading=10, textColor=colors.white, fontName="Helvetica-Bold"
    )
    cell_style = ParagraphStyle(
        "BriefCell", parent=styles["Normal"], fontSize=7.8, leading=10, textColor=colors.HexColor("#111827")
    )
    muted_style = ParagraphStyle(
        "BriefMuted", parent=styles["Normal"], fontSize=7.5, leading=9.5, textColor=colors.HexColor("#4B5563")
    )
    group_row_style = ParagraphStyle(
        "BriefGroup", parent=styles["Normal"], fontSize=8.5, leading=11, fontName="Helvetica-Bold",
        textColor=colors.HexColor("#1E3A8A"),
    )

    rows: list[dict[str, Any]] = list(state.get("rows", []))
    dnc_groups: list[dict[str, Any]] = list(state.get("do_not_change", []))
    conflicts: list[dict[str, Any]] = list(state.get("conflicts", []))
    answers: dict[str, str] = dict(state.get("answers", {}))
    counts = Counter(str(r.get("status", "pending")) for r in rows)

    story: list[Any] = []
    version = int(state.get("final_version") or 0)
    ver_label = f"v{version}" if version > 0 else "Draft"
    sid = state.get("session_id", "unknown")
    status = state.get("status", "in_review")
    timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    story.append(_p("BriefForge — Packaging Revision Brief", title_style))
    summary = (
        f"Session: {sid}  |  Status: {status} ({ver_label})  |  Generated: {timestamp}  |  "
        f"Rows: {len(rows)} (accepted: {counts['accepted']}, edited: {counts['edited']}, "
        f"rejected: {counts['rejected']}, pending: {counts['pending']})"
    )
    story.append(_p(summary, meta_style))

    warnings: list[str] = list(state.get("warnings", []))
    fallbacks: list[str] = list(state.get("fallbacks", []))
    if warnings or fallbacks:
        notes = [*warnings]
        if fallbacks:
            notes.append(f"Sample fixture data used for: {', '.join(fallbacks)}.")
        story.append(_p("Note: " + " ".join(notes), muted_style))
        story.append(Spacer(1, 4))

    # Six-column brief table grouped by theme
    story.append(_p("1. Revision Brief (Six-Column Change Specification)", section_style))
    col_widths = [
        usable_w * 0.16,  # Element
        usable_w * 0.19,  # Current value
        usable_w * 0.21,  # New value
        usable_w * 0.12,  # Location
        usable_w * 0.18,  # Reason
        usable_w * 0.14,  # Source
    ]
    table_data: list[list[Any]] = [[
        _p("Element", th_style),
        _p("Current value on artwork", th_style),
        _p("New value", th_style),
        _p("Location", th_style),
        _p("Reason", th_style),
        _p("Source", th_style),
    ]]
    table_styles: list[tuple[Any, ...]] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]

    row_idx = 1
    for theme, theme_rows in _group_rows_by_theme(rows):
        label = _THEME_LABELS.get(theme, theme.title())
        table_data.append([_p(label, group_row_style), "", "", "", "", ""])
        table_styles.append(("SPAN", (0, row_idx), (-1, row_idx)))
        table_styles.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor("#EFF6FF")))
        row_idx += 1

        for r in theme_rows:
            rid = r.get("id", f"R{row_idx}")
            rstatus = str(r.get("status", "pending")).upper()
            origin = str(r.get("origin", "implied")).replace("_", " ")
            conf = float(r.get("confidence", 1.0))
            elem_txt = f"{rid} [{rstatus}] — {r.get('element', '')}\n({origin}, conf {conf:.2f})"
            table_data.append([
                _p(elem_txt, cell_style),
                _p(r.get("current_value", ""), cell_style),
                _p(r.get("new_value", ""), cell_style),
                _p(r.get("location", ""), cell_style),
                _p(r.get("reason", ""), cell_style),
                _p(r.get("source", ""), cell_style),
            ])
            if rstatus == "REJECTED":
                table_styles.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor("#FEF2F2")))
            elif row_idx % 2 == 0:
                table_styles.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor("#F9FAFB")))
            row_idx += 1

    brief_table = Table(table_data, colWidths=col_widths, repeatRows=1)
    brief_table.setStyle(TableStyle(table_styles))
    story.append(brief_table)

    # Do-Not-Change list
    if dnc_groups:
        story.append(Spacer(1, 8))
        story.append(_p("2. Do-Not-Change List", section_style))
        dnc_data: list[list[Any]] = [[
            _p("Group", th_style),
            _p("Elements to preserve", th_style),
            _p("Designer note", th_style),
        ]]
        for g in dnc_groups:
            items = ", ".join(str(x) for x in g.get("items", [])[:12])
            extra = len(g.get("items", [])) - 12
            if extra > 0:
                items += f" (+{extra} more)"
            dnc_data.append([
                _p(g.get("group", ""), cell_style),
                _p(items or ", ".join(g.get("element_ids", [])), muted_style),
                _p(g.get("note", ""), cell_style),
            ])
        dnc_table = Table(dnc_data, colWidths=[usable_w * 0.22, usable_w * 0.48, usable_w * 0.30], repeatRows=1)
        dnc_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#374151")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(dnc_table)

    # Conflicts summary
    if conflicts:
        story.append(Spacer(1, 8))
        story.append(_p("3. Detected Conflicts & Resolutions", section_style))
        c_data: list[list[Any]] = [[
            _p("ID", th_style),
            _p("Type", th_style),
            _p("Description", th_style),
            _p("Resolution", th_style),
        ]]
        for c in conflicts:
            cid = str(c.get("id", ""))
            chosen = answers.get(cid) or c.get("default_option", "")
            c_data.append([
                _p(cid, cell_style),
                _p(c.get("kind", ""), cell_style),
                _p(c.get("description", ""), cell_style),
                _p(chosen, cell_style),
            ])
        c_table = Table(c_data, colWidths=[usable_w * 0.08, usable_w * 0.16, usable_w * 0.46, usable_w * 0.30], repeatRows=1)
        c_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#991B1B")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(c_table)

    # Annotated artwork page thumbnail
    with tempfile.TemporaryDirectory() as tmp_dir:
        if pdf_path.exists():
            thumb_path = Path(tmp_dir) / "annotated.png"
            annotate(state, pdf_path, thumb_path, dpi=120)
            img_w, img_h = ImageReader(str(thumb_path)).getSize()
            max_w = usable_w
            max_h = usable_h - 32
            scale = min(max_w / img_w, max_h / img_h)
            story.append(PageBreak())
            story.append(_p("Annotated Artwork Map (Callouts match Revision Brief IDs)", section_style))
            story.append(Image(str(thumb_path), width=img_w * scale, height=img_h * scale))

        doc = SimpleDocTemplate(
            str(out),
            pagesize=page_size,
            leftMargin=margin,
            rightMargin=margin,
            topMargin=margin,
            bottomMargin=margin,
            title=f"BriefForge Revision Brief ({sid})",
        )
        doc.build(story)

    return out


def brief_xlsx(state: dict[str, Any], out: Path) -> Path:
    """Export the revision brief, Do-Not-Change list, and conflicts/questions to an XLSX workbook."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    header_fill = PatternFill(start_color="111827", end_color="111827", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    wrap_top = Alignment(vertical="top", wrap_text=True)

    # Sheet 1: Revision Brief
    ws = wb.active
    assert ws is not None
    ws.title = "Revision Brief"
    headers = [
        "ID", "Theme", "Origin", "Status", "Confidence",
        "Element", "Current Value", "New Value", "Location", "Reason", "Source", "Flags",
    ]
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = wrap_top
    ws.freeze_panes = "A2"

    for r in state.get("rows", []):
        ws.append([
            r.get("id", ""),
            r.get("theme", ""),
            r.get("origin", ""),
            r.get("status", ""),
            r.get("confidence", ""),
            r.get("element", ""),
            r.get("current_value", ""),
            r.get("new_value", ""),
            r.get("location", ""),
            r.get("reason", ""),
            r.get("source", ""),
            ", ".join(r.get("flags", [])),
        ])
    for row_cells in ws.iter_rows(min_row=2):
        for cell in row_cells:
            cell.alignment = wrap_top

    widths = [8, 12, 14, 12, 12, 28, 34, 34, 22, 38, 28, 20]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w

    # Sheet 2: Do Not Change
    ws_dnc = wb.create_sheet("Do Not Change")
    dnc_headers = ["Group", "Note", "Element IDs", "Items"]
    ws_dnc.append(dnc_headers)
    for col_idx in range(1, len(dnc_headers) + 1):
        cell = ws_dnc.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
    ws_dnc.freeze_panes = "A2"
    for g in state.get("do_not_change", []):
        ws_dnc.append([
            g.get("group", ""),
            g.get("note", ""),
            ", ".join(g.get("element_ids", [])),
            "; ".join(g.get("items", [])),
        ])
    for idx, w in enumerate([24, 40, 26, 60], start=1):
        ws_dnc.column_dimensions[get_column_letter(idx)].width = w
    for row_cells in ws_dnc.iter_rows(min_row=2):
        for cell in row_cells:
            cell.alignment = wrap_top

    # Sheet 3: Conflicts & Questions
    ws_cq = wb.create_sheet("Conflicts & Questions")
    cq_headers = ["Category", "ID", "Kind / Rule", "Prompt / Description", "Chosen / Default", "Evidence / Why"]
    ws_cq.append(cq_headers)
    for col_idx in range(1, len(cq_headers) + 1):
        cell = ws_cq.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
    ws_cq.freeze_panes = "A2"
    answers: dict[str, str] = dict(state.get("answers", {}))
    for c in state.get("conflicts", []):
        cid = str(c.get("id", ""))
        ev = "; ".join(f"{k}: {v}" for k, v in c.get("evidence", {}).items())
        ws_cq.append(["Conflict", cid, c.get("kind", ""), c.get("description", ""), answers.get(cid) or c.get("default_option", ""), ev])
    for q in state.get("questions", []):
        qid = str(q.get("id", ""))
        ws_cq.append(["Question", qid, q.get("rule_id") or "", q.get("prompt", ""), answers.get(qid) or q.get("default", ""), q.get("why_we_ask", "")])
    for idx, w in enumerate([12, 14, 18, 44, 28, 44], start=1):
        ws_cq.column_dimensions[get_column_letter(idx)].width = w
    for row_cells in ws_cq.iter_rows(min_row=2):
        for cell in row_cells:
            cell.alignment = wrap_top

    wb.save(out)
    return out


def brief_csv(state: dict[str, Any], out: Path) -> Path:
    """Export the revision brief rows as a UTF-8 CSV file."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "id", "theme", "origin", "status", "confidence",
        "element", "current_value", "new_value", "location", "reason", "source", "flags",
    ]
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in state.get("rows", []):
            writer.writerow({
                "id": r.get("id", ""),
                "theme": r.get("theme", ""),
                "origin": r.get("origin", ""),
                "status": r.get("status", ""),
                "confidence": r.get("confidence", ""),
                "element": r.get("element", ""),
                "current_value": r.get("current_value", ""),
                "new_value": r.get("new_value", ""),
                "location": r.get("location", ""),
                "reason": r.get("reason", ""),
                "source": r.get("source", ""),
                "flags": ", ".join(r.get("flags", [])),
            })
    return out
