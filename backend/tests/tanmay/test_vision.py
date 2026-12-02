"""
WHAT THIS FILE IS FOR
  Tests the "beyond live text" robustness work, with a fake vision model (offline, deterministic):
    * vision.py — box conversion; only graphics not already covered by an extracted element are added
      (no duplicates of text badges or photos); barcode digits attach to the barcode element; new ids
      continue the E### numbering; results are cached only when complete; a missing model gives a
      warning, never a crash;
    * OCR — a flattened PDF (page turned into an image, no live text) is transcribed into text
      elements marked source="ocr" with a "verify" warning;
    * panels — a dieline with fold lines but NO panel labels gets front / back / side from content;
    * rules + Do-Not-Change — a bee illustration is flagged when honey is removed, the Certified Vegan
      mark joins the dietary-claim row, logos go to brand identity and marks to claims;
    * OCR robustness — an unbalanced "(" in an OCR'd ingredient list still yields "Honey (1%)".

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards pipeline/vision.py, extract.name_unlabelled_panels, the imagery part of
  ripple R-ING-03 and the graphic handling in assemble.do_not_change.

ON THE FRONTEND
  Nothing visible; it guarantees logos, marks and OCR'd text appear correctly in the viewer and brief.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from app import config
from app.llm import gateway
from app.models import ArtworkElement, BBox, ElementKind, EmailChange, Locator
from app.pipeline import vision
from app.pipeline.assemble import do_not_change
from app.pipeline.extract import EXTRACTOR_VERSION, extract, normalize
from app.pipeline.locator import locate
from app.pipeline.ripple import ripple


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(config, "LLM_CACHE_DIR", tmp_path / "llm")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    (tmp_path / "llm").mkdir()
    monkeypatch.setattr(config, "DEMO_OFFLINE", False)
    yield
    gateway.set_client(None)


def fake_vision(graphics: list[dict[str, Any]], blocks: list[dict[str, Any]] | None = None) -> list[str]:
    """Answer the graphics prompt with `graphics` and the OCR prompt with `blocks`; record prompts seen."""
    seen: list[str] = []

    def fn(model: str, messages: list[dict[str, Any]], temperature: float) -> str:
        assert messages[-1].get("images"), "vision prompts must carry the page image"
        system = messages[0]["content"]
        seen.append("ocr" if "Transcribe" in system else "graphics")
        if "Transcribe" in system:
            return json.dumps({"blocks": blocks or []})
        return json.dumps({"graphics": graphics})
    gateway.set_client(fn)
    return seen


def box(x0: float, y0: float, x1: float, y1: float, w: float, h: float) -> list[float]:
    """PDF points -> Gemini box_2d [ymin, xmin, ymax, xmax] on 0-1000."""
    return [y0 / h * 1000, x0 / w * 1000, y1 / h * 1000, x1 / w * 1000]


# ---------------------------------------------------------------- box conversion
def test_to_bbox_converts_and_rejects_malformed() -> None:
    b = vision.to_bbox([100, 200, 300, 400], page_w=1000, page_h=500)
    assert b is not None and (b.x0, b.y0, b.x1, b.y1) == (200, 50, 400, 150)
    assert vision.to_bbox([1, 2, 3], 100, 100) is None
    assert vision.to_bbox([300, 400, 100, 200], 100, 100) is None          # inverted box


# ---------------------------------------------------------------- graphics on the real sample
def test_graphics_added_without_duplicates_and_barcode_digits() -> None:
    pdf = config.SAMPLES_DIR / "artwork.pdf"
    ex = extract(pdf)
    w, h = ex["page_sizes"][0]["width"], ex["page_sizes"][0]["height"]
    fake_vision([
        {"label": "Certified Vegan Mark", "kind": "certification", "text": "CERTIFIED VEGAN",
         "box_2d": box(977, 311, 1048, 383, w, h)},
        {"label": "No Added Sugar Badge", "kind": "claim_badge", "text": "NO ADDED SUGAR",
         "box_2d": box(174, 203, 239, 268, w, h)},                          # already live text -> skipped
        {"label": "Granola Bowl Photo", "kind": "photo", "box_2d": box(676, 568, 1054, 850, w, h)},  # skipped
        {"label": "Barcode", "kind": "barcode", "text": "1 20000 00003 6", "box_2d": box(85, 787, 171, 826, w, h)},
    ])
    out = vision.enrich(ex, pdf)
    graphics = [e for e in out["elements"] if e["kind"] == "graphic"]
    assert [g["text"] for g in graphics] == ["Certified Vegan Mark"]          # label already holds the words
    assert "certified vegan" in graphics[0]["search_text"]
    assert graphics[0]["source"] == "vision" and graphics[0]["panel"] == "top_flap_front"
    assert graphics[0]["id"] == f"E{len(ex['elements']) + 1:03d}"         # numbering continues
    barcode = next(e for e in out["elements"] if e["kind"] == "barcode")
    assert "120000000036" in barcode["text"]
    assert out["vision"] == {"graphics": 1, "ocr_blocks": 0, "complete": True}
    assert (config.CACHE_DIR / ex["hash"] / f"vision-v{EXTRACTOR_VERSION}.json").exists()   # complete -> cached


def test_missing_model_warns_and_does_not_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    pdf = config.SAMPLES_DIR / "artwork.pdf"
    ex = extract(pdf)
    out = vision.enrich(ex, pdf)
    assert len(out["elements"]) == len(ex["elements"])
    assert any("could not be checked" in w for w in out["warnings"])
    assert out["vision"]["complete"] is False
    assert not (config.CACHE_DIR / ex["hash"] / f"vision-v{EXTRACTOR_VERSION}.json").exists()


# ---------------------------------------------------------------- OCR on a flattened PDF
def test_flattened_pdf_is_read_by_ocr(tmp_path: Path) -> None:
    src = pymupdf.open(config.SAMPLES_DIR / "artwork.pdf")[0]
    doc = pymupdf.open()
    page = doc.new_page(width=src.rect.width, height=src.rect.height)
    page.insert_image(page.rect, pixmap=src.get_pixmap(dpi=72))
    flat = tmp_path / "flat.pdf"
    doc.save(flat)
    ex = extract(flat, use_cache=False)
    assert not [e for e in ex["elements"] if e["kind"] == "text"]            # no live text at all
    w, h = ex["page_sizes"][0]["width"], ex["page_sizes"][0]["height"]
    seen = fake_vision([], blocks=[
        {"text": "480g", "box_2d": box(180, 779, 210, 800, w, h)},
        {"text": "INGREDIENTS: Oats, Dried Fruit (Blueberries, Honey (1%), Salt.", "box_2d": box(135, 593, 245, 678, w, h)},
    ])
    out = vision.enrich(ex, flat)
    assert seen == ["ocr", "graphics"]
    ocr = [ArtworkElement(**e) for e in out["elements"] if e["source"] == "ocr"]
    assert [e.text for e in ocr][0] == "480g" and all(e.confidence < 0.8 for e in ocr)
    assert any("text comes from OCR" in w for w in out["warnings"])
    # The OCR'd list has an unbalanced "(": the locator still isolates the ingredient.
    ch = EmailChange(id="C1", theme="recipe", action="replace", target_description="Honey",
                     old_value="honey", new_value="date syrup", source_quote="q")
    assert list(locate([ch], ocr)[0].matched_text.values()) == ["Honey (1%)"]


# ---------------------------------------------------------------- panels without dieline labels
def test_panels_named_from_content_when_dieline_has_no_labels(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=400)
    page.draw_line((0, 100), (800, 100))                                     # top fold, full width
    for x0, x1 in ((0, 300), (300, 500), (500, 800)):                        # bottom fold, tiled per panel
        page.draw_line((x0, 300), (x1, 300))
    page.insert_text((60, 180), "INGREDIENTS: Oats, Honey.", fontsize=8)
    page.insert_text((320, 200), "CRUNCH", fontsize=36)
    page.insert_text((520, 180), "Store in a cool place.", fontsize=8)
    pdf = tmp_path / "unlabelled.pdf"
    doc.save(pdf)
    ex = extract(pdf, use_cache=False)
    panel_by_text = {e["text"]: e["panel"] for e in ex["elements"] if e["kind"] == "text"}
    assert panel_by_text["CRUNCH"] == "front"
    assert panel_by_text["INGREDIENTS: Oats, Honey."] == "back"
    assert panel_by_text["Store in a cool place."] == "side"
    assert any("named from their content" in w for w in ex["warnings"])


# ---------------------------------------------------------------- rules + Do-Not-Change with graphics
def el(eid: str, text: str, kind: ElementKind = "text", y: float = 100, panel: str = "back",
       extra: str = "") -> ArtworkElement:
    return ArtworkElement(id=eid, page=1, panel=panel, kind=kind, text=text, search_text=normalize(f"{text} {extra}"),
                          bbox=BBox(x0=10, y0=y, x1=200, y1=y + 10), font_size=8,
                          source="vision" if kind == "graphic" else "pdf")


def test_bee_illustration_flagged_when_honey_leaves() -> None:
    els = [el("E1", "INGREDIENTS: Oats, Honey (2%)."),
           el("E2", "Bee Illustration", kind="graphic", y=400, panel="front", extra="a cartoon bee illustration")]
    ch = EmailChange(id="C1", theme="recipe", action="replace", target_description="Honey",
                     old_value="honey", new_value="date syrup", source_quote="q")
    rows = ripple([ch], [Locator(change_id="C1", element_ids=["E1"])], els, use_llm=False)
    imagery = [r for r in rows if r.rule_id == "R-ING-03"]
    assert len(imagery) == 1 and imagery[0].element_ids == ["E2"]
    assert imagery[0].new_value == "Remove or replace the image"


def test_vegan_mark_joins_dietary_row_and_graphics_grouped() -> None:
    els = [el("E1", "INGREDIENTS: Oats, Honey (2%)."), el("E2", "Suitable for vegans", y=200),
           el("E3", "Certified Vegan Mark: CERTIFIED VEGAN", kind="graphic", y=400, panel="front"),
           el("E4", "Acme Logo", kind="graphic", y=500, panel="front"),
           el("E5", "USDA Organic Mark", kind="graphic", y=600, panel="front"),
           el("E6", "PRODUCED BY ACME FOODS", y=700)]
    ch = EmailChange(id="C1", theme="recipe", action="replace", target_description="Honey",
                     old_value="honey", new_value="date syrup", source_quote="q")
    rows = ripple([ch], [Locator(change_id="C1", element_ids=["E1"])], els, use_llm=False)
    diet = next(r for r in rows if r.rule_id == "R-ING-07")
    assert "E3" in diet.element_ids                                         # the mark, not just the copy
    groups = {g.group: g.element_ids for g in do_not_change([], els)}
    assert "E4" in groups["Brand identity"] and "E5" in groups["Claims and certifications"]
