"""
WHAT THIS FILE IS FOR
  Sees what text extraction cannot: one Gemini vision call per page on the rendered artwork.
    * Graphics: logos, certification marks (Certified Vegan, USDA Organic…), claim badges, recycling
      symbols, icons, mascots and pictorial illustrations (a bee, a honey dipper, fruit). Each one that
      is NOT already covered by an extracted element becomes a new ArtworkElement (kind="graphic",
      source="vision") with its own id and bounding box — so rules can flag a vegan mark or a bee icon,
      and the Do-Not-Change list can protect logos. Barcode digits read from the image are attached to
      the existing barcode element.
    * OCR: a page with (almost) no live text — artwork outlined to curves — is transcribed block by block
      into text elements (source="ocr", lower confidence) with a "verify visually" warning.
  Closed-world rule preserved: the model's findings become extracted elements with ids; nothing later
  can cite text that is not attached to an element. If no model is available, extraction is returned
  unchanged with a warning (the pipeline still runs on live text).

WHERE IT SITS IN THE WORKFLOW
  graph node `extract`:  extract(pdf) -> enrich(extraction, pdf) [this file] -> state.elements
      -> locator / ripple (R-ING-03 imagery, R-ING-07 vegan mark) / assemble (Do-Not-Change groups)
  Calls llm/gateway.complete_json(images=[page PNG]); replies are cached (offline demo works) and the
  enriched extraction is cached per PDF in data/cache/<hash>/vision.json.

ON THE FRONTEND
  Extra highlight boxes on the artwork viewer for logos, marks and icons; rows such as
  "Dietary claim — DIETARY INFORMATION…, Certified Vegan mark"; and an "extracted by OCR, verify
  visually" banner when a page had no live text.

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Annotated, Any, Literal

import pymupdf
from pydantic import BaseModel, BeforeValidator, Field

from .. import config
from ..llm import gateway
from ..models import ArtworkElement, BBox, Panel
from .extract import EXTRACTOR_VERSION, normalize, panel_at, pdf_hash

log = logging.getLogger("briefforge.vision")

VISION_DPI = 110            # ~2000 px wide for a typical flat carton: legible marks, modest upload
MAX_RASTER_DPI = 250        # photos / scans render at their own resolution, up to this
LIVE_TEXT_MIN_CHARS = 20    # fewer live characters than this on a page -> run OCR (outlined artwork)

GRAPHICS_PROMPT = """You inspect packaging artwork. List every NON-TEXT-COPY graphic element: logos, brand marks,
certification marks (organic, vegan, kosher...), claim badges, recycling symbols, icons, mascots, pictorial
illustrations (e.g. bees, honey dippers, fruit), photographs and barcodes. Ignore blocks of plain body text and
ignore printer/dieline marks (fold lines, 'Orientation', crop marks).
Return ONLY JSON: {"graphics": [{"label": "<short name>", "kind": "logo|certification|claim_badge|recycling|icon|mascot|illustration|photo|barcode",
"text": "<any words inside it, verbatim, or empty>", "depicts": "<what it shows, a few words>",
"box_2d": [ymin, xmin, ymax, xmax]}]} with coordinates normalised to 0-1000 over the whole image."""

OCR_PROMPT = """This packaging artwork page has no live text layer (it was outlined). Transcribe every block of
readable text exactly as printed (keep capitalisation, punctuation, quotes and '&'), one entry per visually
separate block (a heading, a paragraph, an ingredient list, a badge). Ignore printer/dieline marks.
Return ONLY JSON: {"blocks": [{"text": "<verbatim>", "box_2d": [ymin, xmin, ymax, xmax]}]} with coordinates
normalised to 0-1000 over the whole image."""

GraphicKind = Literal["logo", "certification", "claim_badge", "recycling", "icon", "mascot", "illustration",
                      "photo", "barcode", "other"]


def _flat_box(v: Any) -> Any:
    """Some models wrap the box in an extra list ([[ymin, xmin, ymax, xmax]]); accept that shape."""
    while isinstance(v, list) and len(v) == 1 and isinstance(v[0], list):
        v = v[0]
    return v


Box2D = Annotated[list[float], BeforeValidator(_flat_box)]


class _Graphic(BaseModel):
    label: str = ""
    kind: str = "other"
    text: str = ""
    depicts: str = ""
    box_2d: Box2D = Field(default_factory=list)


class _GraphicsReply(BaseModel):
    graphics: list[_Graphic] = Field(default_factory=list)


class _Block(BaseModel):
    text: str = ""
    box_2d: Box2D = Field(default_factory=list)


class _OcrReply(BaseModel):
    blocks: list[_Block] = Field(default_factory=list)


# ---------------------------------------------------------------- geometry helpers
def to_bbox(box_2d: list[float], page_w: float, page_h: float) -> BBox | None:
    """Gemini's [ymin, xmin, ymax, xmax] on a 0-1000 scale -> BBox in PDF points (None if malformed)."""
    if len(box_2d) != 4:
        return None
    y0, x0, y1, x1 = (max(0.0, min(1000.0, float(v))) for v in box_2d)
    if x1 <= x0 or y1 <= y0:
        return None
    return BBox(x0=x0 * page_w / 1000, y0=y0 * page_h / 1000, x1=x1 * page_w / 1000, y1=y1 * page_h / 1000)


def _inside(inner: BBox, outer: BBox, pad: float = 4.0) -> bool:
    """Centre of `inner` lies within `outer` (padded)."""
    return outer.x0 - pad <= inner.cx <= outer.x1 + pad and outer.y0 - pad <= inner.cy <= outer.y1 + pad


def _overlap_ratio(a: BBox, b: BBox) -> float:
    """Intersection area / area of `a`."""
    w = min(a.x1, b.x1) - max(a.x0, b.x0)
    h = min(a.y1, b.y1) - max(a.y0, b.y0)
    area = (a.x1 - a.x0) * (a.y1 - a.y0)
    return (w * h / area) if w > 0 and h > 0 and area > 0 else 0.0


def render_dpi(page: pymupdf.Page) -> int:
    """Vector artwork renders at VISION_DPI. A page that is mostly one photo / scan renders at that image's
    own resolution (capped), so OCR sees every pixel the photo has instead of a downsampled copy."""
    best = VISION_DPI
    area = page.rect.width * page.rect.height
    for info in page.get_image_info():
        x0, y0, x1, y1 = info["bbox"]
        w_pt, h_pt = x1 - x0, y1 - y0
        if w_pt <= 0 or h_pt <= 0 or (w_pt * h_pt) < 0.5 * area:
            continue                                   # small images (logos, photos in a layout) don't decide
        native = int(info["width"] / (w_pt / 72))
        best = max(best, min(MAX_RASTER_DPI, native))
    return best


def page_png(pdf_path: str | Path, page_no: int, dpi: int | None = None) -> bytes:
    """Deterministic PNG of one page (same bytes every run -> stable LLM cache key)."""
    page = pymupdf.open(pdf_path)[page_no - 1]
    return page.get_pixmap(dpi=dpi or render_dpi(page)).tobytes("png")


# ---------------------------------------------------------------- the two passes
def detect_graphics(png: bytes, page_no: int, page_w: float, page_h: float, existing: list[ArtworkElement],
                    panels: list[Panel]) -> tuple[list[ArtworkElement], dict[str, str]]:
    """Graphics not already represented by an extracted element, plus barcode digits {barcode_id: digits}."""
    reply: _GraphicsReply = gateway.complete_json(
        GRAPHICS_PROMPT, "Find every graphic element on this carton artwork.",
        model=config.REASONING_MODEL, schema=_GraphicsReply, images=[png])
    page_els = [e for e in existing if e.page == page_no and e.kind != "dieline"]
    new: list[ArtworkElement] = []
    digits: dict[str, str] = {}
    for g in reply.graphics:
        box = to_bbox(g.box_2d, page_w, page_h)
        if box is None:
            continue
        if g.kind == "barcode":
            bar = next((e for e in page_els if e.kind == "barcode" and _overlap_ratio(e.bbox, box) > 0.3), None)
            num = re.sub(r"\D", "", g.text)
            if bar is not None and 8 <= len(num) <= 14:
                digits[bar.id] = num
            continue
        if g.kind == "photo" or any(_inside(e.bbox, box) for e in page_els):
            continue                       # already an image or text element: extraction stays the source of truth
        label = " ".join(g.label.split()) or g.kind
        words = " ".join(g.text.split())
        text = f"{label}: {words}" if words and normalize(words) not in normalize(label) else label
        new.append(ArtworkElement(
            id="", page=page_no, panel=panel_at(box, panels, page_w, page_h), kind="graphic", text=text,
            search_text=normalize(f"{label} {words} {g.depicts} {g.kind}"), bbox=box,
            source="vision", confidence=0.8))
    return new, digits


def ocr_page(png: bytes, page_no: int, page_w: float, page_h: float, panels: list[Panel]) -> list[ArtworkElement]:
    """Text blocks transcribed from the image of a page that has no live text."""
    reply: _OcrReply = gateway.complete_json(
        OCR_PROMPT, "Transcribe every text block on this artwork page.",
        model=config.REASONING_MODEL, schema=_OcrReply, images=[png])
    out: list[ArtworkElement] = []
    for b in reply.blocks:
        box = to_bbox(b.box_2d, page_w, page_h)
        text = " ".join(b.text.split())
        if box is None or not text:
            continue
        out.append(ArtworkElement(id="", page=page_no, panel=panel_at(box, panels, page_w, page_h), kind="text", text=text,
                                  search_text=normalize(text), bbox=box, source="ocr", confidence=0.7))
    return out


# ---------------------------------------------------------------- public API
def enrich(extraction: dict[str, Any], pdf_path: str | Path, use_cache: bool = True) -> dict[str, Any]:
    """Extraction dict (from extract()) plus vision graphics, barcode digits and OCR text.
    New elements continue the E### numbering. Never raises for a missing / busy model."""
    # Vision results reference element ids, so they are versioned with the extractor.
    cache = config.CACHE_DIR / pdf_hash(Path(pdf_path)) / f"vision-v{EXTRACTOR_VERSION}.json"
    if use_cache and cache.exists():
        return json.loads(cache.read_text())

    out = json.loads(json.dumps(extraction))                       # deep copy; never mutate the caller's dict
    elements = [ArtworkElement(**e) for e in out["elements"]]
    panels = [Panel(**p) for p in out["panels"]]
    warnings: list[str] = list(out.get("warnings", []))
    added: list[ArtworkElement] = []
    complete = True
    graphics_pages = config.VISION_MAX_PAGES
    if len(out["page_sizes"]) > graphics_pages:
        warnings.append(f"Logos, marks and icons were checked on the first {graphics_pages} of "
                        f"{len(out['page_sizes'])} pages only (VISION_MAX_PAGES).")
    for page_no, size in enumerate(out["page_sizes"], 1):
        page_panels = [p for p in panels if p.page == page_no]
        live_chars = sum(len(e.text) for e in elements if e.page == page_no and e.kind == "text" and e.source == "pdf")
        needs_ocr = live_chars < LIVE_TEXT_MIN_CHARS
        if not needs_ocr and page_no > graphics_pages:
            continue                                   # long documents: one vision call per page is too slow
        png = page_png(pdf_path, page_no)
        try:
            if needs_ocr:
                ocr = ocr_page(png, page_no, size["width"], size["height"], page_panels)
                added += ocr                           # extract() already warned that this page is OCR'd
            if page_no > graphics_pages:
                continue
            graphics, digits = detect_graphics(png, page_no, size["width"], size["height"],
                                               elements + added, page_panels)
            added += graphics
            for e in elements:
                if e.id in digits:
                    e.text = f"Barcode {digits[e.id]} (digits read from the image)"
                    e.search_text = normalize(e.text) + " barcode upc ean gtin"
        except (gateway.LLMUnavailable, gateway.LLMBadOutput) as exc:
            complete = False
            log.warning("vision pass skipped for page %d: %s", page_no, exc)
            warnings.append(f"Page {page_no}: logos, marks and icons could not be checked (AI vision unavailable).")

    next_no = 1 + max((int(e.id[1:]) for e in elements if e.id[1:].isdigit()), default=0)
    for i, e in enumerate(added):
        e.id = f"E{next_no + i:03d}"
    out["elements"] = [e.model_dump() for e in elements + added]
    out["warnings"] = warnings
    out["vision"] = {"graphics": sum(1 for e in added if e.kind == "graphic"),
                     "ocr_blocks": sum(1 for e in added if e.source == "ocr"), "complete": complete}
    if complete and use_cache:                                     # only cache a full result
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out
