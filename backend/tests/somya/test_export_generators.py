"""
WHAT THIS FILE IS FOR
  Focused unit tests for BriefForge export generators in backend/app/export/pdf_brief.py
  (Part 7.1: brief_csv and brief_xlsx).

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest -> export/pdf_brief.py (csv / openpyxl).

ON THE FRONTEND
  Guards the CSV and XLSX files downloaded in Step 4 ("Export").
"""
from __future__ import annotations

import copy
import csv
import hashlib
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from openpyxl import load_workbook

from app import config
from app.export.annotate import annotate
from app.export.pdf_brief import BRIEF_COLUMNS, DNC_COLUMNS, brief_csv, brief_pdf, brief_xlsx


def _sample_state() -> dict[str, Any]:
    return {
        "session_id": "sess-123",
        "status": "final",
        "final_version": 1,
        "rows": [
            {
                "id": "R1",
                "origin": "requested",
                "theme": "weight",
                "element": "Net weight statement",
                "current_value": "480g",
                "new_value": "600g",
                "location": "Back panel, page 1",
                "element_ids": ["E030"],
                "reason": "Pack size increases from 480 g to 600 g.",
                "source": "Email S1: “from 480 g to 600 g”",
                "confidence": 0.97,
                "status": "accepted",
                "flags": [],
            },
            {
                "id": "R2",
                "origin": "implied",
                "theme": "weight",
                "element": "Servings per container",
                "current_value": "8 servings per container",
                "new_value": "about 7 servings per container (600 g ÷ 85 g)",
                "location": "Left panel, page 1",
                "element_ids": ["E035"],
                "reason": "Recalculated for 600 g — café & résumé test.",
                "source": "Rule R-WEIGHT-03",
                "confidence": 0.85,
                "status": "edited",
                "flags": ["default_applied", "checked"],
            },
        ],
        "do_not_change": [
            {
                "group": "Brand identity",
                "element_ids": ["E001", "E008"],
                "items": ["GRANOLA", "DANCING FISH"],
                "note": "Logo and brand name stay unchanged.",
            },
            {
                "group": "Rejected changes",
                "element_ids": ["E059"],
                "items": ["NO ADDED SUGAR"],
                "note": "Reviewer rejected this change.",
            },
        ],
    }


def test_brief_csv_valid_output_unicode_and_do_not_change(tmp_path: Path) -> None:
    state = _sample_state()
    snapshot = copy.deepcopy(state)
    out_path = tmp_path / "nested" / "brief.csv"

    returned = brief_csv(state, out_path)
    assert returned == out_path
    assert out_path.is_file()
    assert state == snapshot

    with out_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))

    assert tuple(rows[0]) == BRIEF_COLUMNS
    assert rows[1][0] == "R1"
    assert rows[1][2] == "Net weight statement"
    assert rows[1][3] == "480g"
    assert rows[1][4] == "600g"
    assert rows[1][7] == "Email S1: “from 480 g to 600 g”"
    assert rows[1][8] == "requested"
    assert rows[1][9] == "accepted"
    assert rows[1][10] == "0.97"

    assert rows[2][0] == "R2"
    assert "600 g ÷ 85 g" in rows[2][4]
    assert "café & résumé" in rows[2][6]
    assert rows[2][11] == "default_applied, checked"

    # Separate Do-Not-Change section
    assert rows[3] == []
    assert rows[4] == ["DO NOT CHANGE"]
    assert tuple(rows[5]) == DNC_COLUMNS
    assert rows[6] == ["Brand identity", "GRANOLA; DANCING FISH", "E001, E008", "Logo and brand name stay unchanged."]
    assert rows[7][0] == "Rejected changes"


def test_brief_csv_handles_empty_rows_and_missing_optional_fields(tmp_path: Path) -> None:
    state: dict[str, Any] = {
        "rows": [{"element": "Tagline", "new_value": "New copy"}],
    }
    snapshot = copy.deepcopy(state)
    out_path = tmp_path / "minimal.csv"

    assert brief_csv(state, out_path) == out_path
    assert state == snapshot

    with out_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))

    assert tuple(rows[0]) == BRIEF_COLUMNS
    assert rows[1][2] == "Tagline"
    assert rows[1][4] == "New copy"
    assert rows[1][0] == ""
    assert rows[1][10] == ""
    assert rows[1][11] == ""
    assert rows[3] == ["DO NOT CHANGE"]
    assert tuple(rows[4]) == DNC_COLUMNS

    empty_out = tmp_path / "empty.csv"
    assert brief_csv({}, empty_out) == empty_out
    with empty_out.open("r", encoding="utf-8-sig", newline="") as fh:
        empty_rows = list(csv.reader(fh))
    assert tuple(empty_rows[0]) == BRIEF_COLUMNS
    assert empty_rows[2] == ["DO NOT CHANGE"]


def test_brief_xlsx_valid_worksheets_unicode_and_do_not_change(tmp_path: Path) -> None:
    state = _sample_state()
    snapshot = copy.deepcopy(state)
    out_path = tmp_path / "nested" / "brief.xlsx"

    returned = brief_xlsx(state, out_path)
    assert returned == out_path
    assert out_path.is_file()
    assert state == snapshot

    wb = load_workbook(out_path)
    try:
        assert wb.sheetnames == ["Change Brief", "Do Not Change"]

        ws_brief = wb["Change Brief"]
        brief_rows = list(ws_brief.iter_rows(values_only=True))
        assert tuple(brief_rows[0]) == BRIEF_COLUMNS
        assert len(brief_rows) == 3
        assert brief_rows[1][0] == "R1"
        assert brief_rows[1][7] == "Email S1: “from 480 g to 600 g”"
        assert brief_rows[2][4] == "about 7 servings per container (600 g ÷ 85 g)"
        assert "café & résumé" in str(brief_rows[2][6])
        assert brief_rows[2][11] == "default_applied, checked"

        ws_dnc = wb["Do Not Change"]
        dnc_rows = list(ws_dnc.iter_rows(values_only=True))
        assert tuple(dnc_rows[0]) == DNC_COLUMNS
        assert len(dnc_rows) == 3
        assert dnc_rows[1] == (
            "Brand identity",
            "GRANOLA; DANCING FISH",
            "E001, E008",
            "Logo and brand name stay unchanged.",
        )
        assert dnc_rows[2][0] == "Rejected changes"
    finally:
        wb.close()


def test_brief_xlsx_handles_empty_state_and_missing_optional_fields(tmp_path: Path) -> None:
    state: dict[str, Any] = {
        "rows": [{"element": "Barcode", "new_value": "LEAVE EMPTY"}],
        "do_not_change": [{"group": "Barcode quiet zone"}],
    }
    snapshot = copy.deepcopy(state)
    out_path = tmp_path / "minimal.xlsx"

    assert brief_xlsx(state, out_path) == out_path
    assert state == snapshot

    wb = load_workbook(out_path)
    try:
        ws_brief = wb["Change Brief"]
        brief_rows = list(ws_brief.iter_rows(values_only=True))
        assert tuple(brief_rows[0]) == BRIEF_COLUMNS
        assert brief_rows[1][2] == "Barcode"
        assert brief_rows[1][4] == "LEAVE EMPTY"

        ws_dnc = wb["Do Not Change"]
        dnc_rows = list(ws_dnc.iter_rows(values_only=True))
        assert tuple(dnc_rows[0]) == DNC_COLUMNS
        assert dnc_rows[1][0] == "Barcode quiet zone"
    finally:
        wb.close()

    empty_out = tmp_path / "empty.xlsx"
    assert brief_xlsx({}, empty_out) == empty_out
    wb_empty = load_workbook(empty_out)
    try:
        assert len(list(wb_empty["Change Brief"].iter_rows(values_only=True))) == 1
        assert len(list(wb_empty["Do Not Change"].iter_rows(values_only=True))) == 1
    finally:
        wb_empty.close()


# ---------------------------------------------------------------- Part 7.2: PDF & Annotated PNG
def _make_synthetic_pdf(path: Path, width: float = 400.0, height: float = 300.0) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    page.insert_text(pymupdf.Point(40, 60), "Net Weight 480g", fontsize=14)
    page.insert_text(pymupdf.Point(40, 140), "Ingredients: Oats, Honey (1%)", fontsize=12)
    doc.save(path)
    doc.close()
    return path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_brief_pdf_valid_content_do_not_change_and_unchanged_inputs(tmp_path: Path) -> None:
    pdf_in = _make_synthetic_pdf(tmp_path / "source.pdf")
    pdf_hash_before = _sha256(pdf_in)

    state = _sample_state()
    state["elements"] = [
        {"id": "E030", "page": 1, "bbox": {"x0": 35.0, "y0": 45.0, "x1": 170.0, "y1": 70.0}},
    ]
    snapshot = copy.deepcopy(state)
    out_path = tmp_path / "out" / "brief.pdf"

    returned = brief_pdf(state, pdf_in, out_path)
    assert returned == out_path
    assert out_path.is_file()
    assert state == snapshot
    assert _sha256(pdf_in) == pdf_hash_before

    with pymupdf.open(out_path) as doc:
        assert doc.page_count >= 1
        full_text = "\n".join(str(doc[i].get_text()) for i in range(doc.page_count))

    assert "BriefForge" in full_text
    assert "sess-123" in full_text
    assert "Net weight statement" in full_text
    assert "480g" in full_text
    assert "600g" in full_text
    assert "Do Not Change" in full_text
    assert "Brand identity" in full_text
    assert "DANCING FISH" in full_text


def test_brief_pdf_handles_many_rows_and_long_text_across_pages(tmp_path: Path) -> None:
    pdf_in = _make_synthetic_pdf(tmp_path / "source.pdf")
    long_reason = "Regulatory update requires updating this copy block across panels. " * 6
    state: dict[str, Any] = {
        "session_id": "long-sess",
        "status": "final",
        "final_version": 2,
        "rows": [
            {
                "id": f"R{i}",
                "origin": "requested",
                "theme": "copy",
                "element": f"Element {i} — <Special & Copy>",
                "current_value": f"Current value {i}",
                "new_value": f"New value {i}",
                "location": "Back panel, page 1",
                "reason": long_reason,
                "source": f"Email S{i}",
                "status": "accepted",
                "confidence": 0.92,
                "flags": ["verified"],
            }
            for i in range(1, 22)
        ],
        "do_not_change": [
            {"group": "Brand", "items": ["Logo"], "element_ids": ["E001"], "note": "Keep untouched."}
        ],
    }
    out_path = tmp_path / "long_brief.pdf"

    assert brief_pdf(state, pdf_in, out_path) == out_path
    with pymupdf.open(out_path) as doc:
        assert doc.page_count >= 2
        text = "\n".join(str(doc[i].get_text()) for i in range(doc.page_count))
    assert "R21" in text
    assert "<Special & Copy>" in text


def test_brief_pdf_handles_empty_state(tmp_path: Path) -> None:
    missing_pdf = tmp_path / "no_source.pdf"
    out_path = tmp_path / "empty_brief.pdf"

    assert brief_pdf({}, missing_pdf, out_path) == out_path
    with pymupdf.open(out_path) as doc:
        assert doc.page_count == 1
        text = str(doc[0].get_text())
    assert "No change rows recorded." in text
    assert "No Do-Not-Change groups recorded." in text


def test_annotate_png_valid_resolution_and_visible_callouts(tmp_path: Path) -> None:
    pdf_in = _make_synthetic_pdf(tmp_path / "artwork.pdf", width=400.0, height=300.0)
    pdf_hash_before = _sha256(pdf_in)

    state: dict[str, Any] = {
        "elements": [
            {"id": "E001", "page": 1, "bbox": {"x0": 35.0, "y0": 45.0, "x1": 170.0, "y1": 70.0}},
            {"id": "E002", "page": 1, "bbox": {"x0": 35.0, "y0": 125.0, "x1": 230.0, "y1": 150.0}},
        ],
        "rows": [
            {"id": "R1", "origin": "requested", "status": "accepted", "element_ids": ["E001"]},
            {"id": "R2", "origin": "implied", "status": "rejected", "element_ids": ["E002"]},
        ],
        "conflicts": [],
    }
    snapshot = copy.deepcopy(state)

    out_72 = tmp_path / "ann_72.png"
    out_144 = tmp_path / "ann_144.png"
    assert annotate(state, pdf_in, out_72, dpi=72) == out_72
    assert annotate(state, pdf_in, out_144, dpi=144) == out_144

    assert state == snapshot
    assert _sha256(pdf_in) == pdf_hash_before
    assert out_72.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    pix72 = pymupdf.Pixmap(str(out_72))
    assert pix72.width == 400
    assert pix72.height == 300
    pix144 = pymupdf.Pixmap(str(out_144))
    assert pix144.width == 800
    assert pix144.height == 600

    # Compare against an unannotated render -> callouts visibly changed pixels.
    plain = tmp_path / "plain_72.png"
    annotate({"elements": state["elements"], "rows": []}, pdf_in, plain, dpi=72)
    assert out_72.read_bytes() != plain.read_bytes()


def test_annotate_omits_missing_or_invalid_locations_without_fabricating(tmp_path: Path) -> None:
    pdf_in = _make_synthetic_pdf(tmp_path / "artwork.pdf")
    elements = [
        {"id": "E001", "page": 1, "bbox": {"x0": 100.0, "y0": 50.0, "x1": 50.0, "y1": 80.0}},  # invalid x1 <= x0
        {"id": "E002", "page": 2, "bbox": {"x0": 10.0, "y0": 10.0, "x1": 50.0, "y1": 40.0}},   # page 2 missing
    ]
    unmapped_state: dict[str, Any] = {
        "elements": elements,
        "rows": [
            {"id": "R1", "origin": "requested", "status": "accepted", "element_ids": []},
            {"id": "R2", "origin": "implied", "status": "accepted", "element_ids": ["E999"]},
            {"id": "R3", "origin": "implied", "status": "accepted", "element_ids": ["E001", "E002"]},
        ],
    }
    out_unmapped = tmp_path / "unmapped.png"
    out_empty = tmp_path / "empty.png"
    annotate(unmapped_state, pdf_in, out_unmapped, dpi=72)
    annotate({"elements": elements, "rows": []}, pdf_in, out_empty, dpi=72)
    assert out_unmapped.read_bytes() == out_empty.read_bytes()


@pytest.mark.parametrize("bad_dpi", [0, -72, 10, 35, 301, 2000, True])
def test_annotate_rejects_invalid_dpi(tmp_path: Path, bad_dpi: Any) -> None:
    pdf_in = _make_synthetic_pdf(tmp_path / "artwork.pdf")
    with pytest.raises(ValueError, match="dpi"):
        annotate({}, pdf_in, tmp_path / "bad.png", dpi=bad_dpi)


def test_annotate_closes_pdf_resources_on_success_and_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_in = _make_synthetic_pdf(tmp_path / "artwork.pdf")
    opened_docs: list[pymupdf.Document] = []
    real_open = pymupdf.open

    def _tracking_open(*args: Any, **kwargs: Any) -> pymupdf.Document:
        doc = real_open(*args, **kwargs)
        opened_docs.append(doc)
        return doc

    monkeypatch.setattr(pymupdf, "open", _tracking_open)

    # Success case
    annotate({"elements": [], "rows": []}, pdf_in, tmp_path / "ok.png", dpi=72)
    assert len(opened_docs) >= 1
    assert all(d.is_closed for d in opened_docs)

    # Failure case (force save to fail)
    opened_docs.clear()
    bad_out = tmp_path / "dir_as_file"
    bad_out.mkdir()
    with pytest.raises(Exception):
        annotate({"elements": [], "rows": []}, pdf_in, bad_out, dpi=72)
    assert len(opened_docs) >= 1
    assert all(d.is_closed for d in opened_docs)


def test_annotate_works_on_real_sample_artwork(tmp_path: Path) -> None:
    sample_pdf = config.SAMPLES_DIR / "artwork.pdf"
    if not sample_pdf.is_file():
        pytest.skip("sample artwork not present")
    out_path = tmp_path / "sample_annotated.png"
    state: dict[str, Any] = {
        "rows": [{"id": "R1", "origin": "requested", "status": "accepted", "element_ids": ["E030"]}],
    }
    assert annotate(state, sample_pdf, out_path, dpi=72) == out_path
    assert out_path.is_file() and out_path.stat().st_size > 10_000
