"""
WHAT THIS FILE IS FOR
  Tests pipeline/sheet.py: the sample content sheet is read into the fixed field list with cell
  references (e.g. ingredients at "Content Sheet - US!B26"), and a missing sheet gives {}.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards the content sheet used by reconcile's sheet-vs-artwork conflicts.

ON THE FRONTEND
  Nothing visible; it guarantees the "Content sheet says … (cell)" evidence on conflict cards.

Owner: Shivang.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.pipeline.sheet import read_sheet

SAMPLE_XLSX = Path(__file__).resolve().parents[3] / "data" / "samples" / "content_sheet.xlsx"
pytestmark = pytest.mark.skipif(not SAMPLE_XLSX.exists(), reason="sample content sheet not downloaded")


def test_reads_sample_content_sheet() -> None:
    sheet = read_sheet(SAMPLE_XLSX)
    assert sheet["ingredients"]["cell"] == "Content Sheet - US!B26"
    assert "Honey (9%)" in sheet["ingredients"]["value"]
    assert sheet["net_weight"]["value"] == "480g"
    assert sheet["net_weight"]["cell"] == "Content Sheet - US!B35"
    assert sheet["upc"]["value"] == "1 20000 00003 6"
    assert sheet["upc"]["cell"] == "Content Sheet - US!E12"
    assert sheet["servings"]["value"] == "8"
    assert sheet["nutrition_sodium"]["value"] == "25mg"
    assert sheet["nutrition_total_carbohydrate"]["value"] == "15g"


def test_missing_sheet_returns_empty(tmp_path: Path) -> None:
    assert read_sheet(tmp_path / "does_not_exist.xlsx") == {}
