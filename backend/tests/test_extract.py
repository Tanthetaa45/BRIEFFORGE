"""
WHAT THIS FILE IS FOR
  M1 acceptance test for the extractor on the real sample carton: the weight (480g) and the full
  3-line tagline are found as elements, panels are labelled (ingredients sit on the back panel),
  dieline marks are kept out of artwork copy, the barcode is detected, every bbox lies on the page,
  and the page renders to a PNG.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards pipeline/extract.py: if a change there breaks element finding,
  this fails before teammates' stages (locator, ripple...) silently get wrong input.

ON THE FRONTEND
  Nothing visible; it protects the highlight boxes and the Current value / Location columns.
"""
from pathlib import Path
from typing import Any

import pytest

from app.pipeline.extract import extract, load_elements, normalize, render_page

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "samples" / "artwork.pdf"
pytestmark = pytest.mark.skipif(not SAMPLE.exists(), reason="sample artwork not downloaded")


@pytest.fixture(scope="module")
def ex() -> dict[str, Any]:
    return extract(SAMPLE, use_cache=False)


def test_weight_and_tagline_present(ex: dict[str, Any]) -> None:
    els = load_elements(ex)
    texts = [e.text for e in els if e.kind == "text"]
    assert any("480" in t for t in texts)
    tag = [e for e in els if "tail fins" in e.text]
    assert len(tag) == 1 and tag[0].text.startswith("Start tapping")


def test_panels_labelled(ex: dict[str, Any]) -> None:
    names = {p["name"] for p in ex["panels"]}
    assert {"front", "back"} <= names
    els = load_elements(ex)
    ing = next(e for e in els if e.search_text.startswith("ingredients"))
    assert ing.panel == "back"


def test_dieline_marks_separated(ex: dict[str, Any]) -> None:
    els = load_elements(ex)
    assert not any(e.kind == "text" and normalize(e.text) in {"orientation", "front panel"} for e in els)


def test_barcode_detected(ex: dict[str, Any]) -> None:
    els = load_elements(ex)
    assert any(e.kind == "barcode" for e in els)


def test_bboxes_inside_page(ex: dict[str, Any]) -> None:
    w, h = ex["page_sizes"][0]["width"], ex["page_sizes"][0]["height"]
    for e in load_elements(ex):
        assert -2 <= e.bbox.x0 < e.bbox.x1 <= w + 2
        assert -2 <= e.bbox.y0 < e.bbox.y1 <= h + 2


def test_render(ex: dict[str, Any]) -> None:
    p = render_page(SAMPLE, 1, dpi=72)
    assert p.exists() and p.stat().st_size > 10_000
