"""
WHAT THIS FILE IS FOR
  Reads the artwork PDF and turns it into a list of ArtworkElements: every piece of text with its
  EXACT string, bounding box, font size and panel ("front", "back", "top_flap_back"...), plus the
  barcode and photos. No LLM is used here. This file is the single source of truth about what is
  on the pack: every "Current value on artwork" and every "Location on artwork" in the final brief
  comes from here, never from a model.

  Nothing in this file is specific to the Dancing Fish sample. It relies on generic carton-dieline
  structure (fold lines, dieline label vocabulary) and says "unknown" instead of guessing.

WHERE IT SITS IN THE WORKFLOW
  POST /sessions (upload) -> graph node `extract` -> extract(pdf)            [this file]
      -> elements E001..Enn  -> locator.py (find where each email change sits)
                             -> ripple.py  (find implied changes)
                             -> verify.py  (check each row's current value really is on the pack)
                             -> assemble.py (Do-Not-Change list = every element no row touches)
  GET /sessions/{id}/pages/{n}.png -> render_page() -> the PNG the viewer draws highlights on.
  Results are cached in data/cache/<pdf-hash>/ so the same PDF is never parsed twice.

  Pipeline inside extract():
    _raw_blocks        PyMuPDF text blocks + image boxes, identical overprinted copies removed
    _split_dieline     printer marks ("Orientation", "Front panel", plate codes) split out as kind="dieline"
    _merge_glyph_runs  curved headlines arrive one letter per block -> rebuilt into words
    _merge_stacked     multi-line copy (tagline over 3 lines) joined into one element
    segment_panels     fold lines + dieline labels -> named panel rectangles
    _detect_barcodes   barcode = cluster of >= 15 thin vector bars
    -> sort by panel then reading order -> assign IDs E001.. -> cache -> return

ON THE FRONTEND
  Step 2 "Check" and Step 3 "Review": the artwork viewer shows the page PNG from render_page(), and
  each coloured highlight box is an element's bbox from here (scaled pt -> px). Clicking a brief row
  zooms to these boxes. The "Location on artwork" column ("Back panel, page 1") is built from the
  panel names here via panel_label(). If extraction is unsure, its warnings show as a yellow banner:
  "Locations may be approximate, verify visually."
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pymupdf

from ..config import CACHE_DIR
from ..models import ArtworkElement, BBox, ElementKind, Panel, TextLine

# Shapes used below. PyMuPDF's "dict" output is untyped JSON-like data, so we name it explicitly.
TextDict = dict[str, Any]
HSeg = tuple[int, float, float]   # horizontal line: (y, x_start, x_end)
VSeg = tuple[int, float, float]   # vertical line:   (x, y_start, y_end)

# Printer / dieline annotation vocabulary. These are production marks, not artwork copy, so they must
# never be matched as "the tagline" or listed as something the designer edits.
DIELINE_RE = re.compile(
    r"^(art\s+)?orientation$|^copy\s*free$|^(front|back|left|right|top|bottom|side|base)\s+panel$"
    r"|^principal\s+display\s+panel$|^gl\d+$|^(bleed|glue|glue\s+flap|dieline|trim|cut|crease|fold)$",
    re.I,
)
# Subset of the above that NAMES a panel; used by segment_panels() to label each fold-line column.
PANEL_LABEL_RE = re.compile(r"^(front|back|left|right|top|bottom|side|base)\s+panel$|^principal\s+display\s+panel$", re.I)
TINY_FONT = 3.0  # pt — anything this small is a registration / plate code, not readable copy


# ---------------------------------------------------------------- normalisation
# Map typographic characters to plain ones. Used ONLY for the search copy; the displayed text keeps
# the exact original characters (curly quotes, en-dashes) because the designer must see what is printed.
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                         " ": " ", "＆": "&"})


def normalize(text: str) -> str:
    """Search copy only: lowercase, unified quotes/dashes, '&'->'and', collapsed whitespace.
    The locator compares normalize(email text) with element.search_text, so "shaking & tail" in an
    email matches "shaking and tail" or curly-quoted text on the artwork."""
    t = text.translate(_QUOTES).lower()
    t = t.replace("&", " and ")
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def squash(text: str) -> str:
    """Letter-spacing-proof copy: alphanumerics only. 'Ty p i c a l' and 'Typical' squash to the same."""
    return re.sub(r"[^a-z0-9%]", "", normalize(text))


def _clean_join(lines: list[str]) -> str:
    # Join a block's lines with single spaces (justified text arrives with ragged spacing).
    return re.sub(r"[ \t]+", " ", " ".join(l.strip() for l in lines if l.strip())).strip()


# ---------------------------------------------------------------- raw blocks
@dataclass
class _Blk:
    """Working representation of one text block while it is being cleaned and merged.
    Becomes an ArtworkElement at the end of extract()."""
    lines: list[TextLine]          # each line keeps its own bbox, so a phrase can be highlighted precisely
    size: float                    # largest font size in the block (pt)
    horizontal: bool               # False for rotated / curved text
    single_glyph: bool = False     # one character on its own -> part of curved text, see _merge_glyph_runs
    kind: ElementKind = "text"     # "text" or "dieline" at this stage
    extra: dict[str, Any] = field(default_factory=dict)  # {"line_sizes": [...]}: per-line font sizes

    @property
    def bbox(self) -> BBox:
        # The block's box is the union of its lines' boxes.
        b = self.lines[0].bbox
        for l in self.lines[1:]:
            b = b.union(l.bbox)
        return b

    @property
    def text(self) -> str:
        # Glyph runs are concatenated without spaces (the space glyphs are part of the run);
        # normal blocks join their lines with a single space.
        if self.single_glyph:
            return "".join(l.text for l in self.lines).strip()
        return _clean_join([l.text for l in self.lines])


def _bb(t: Sequence[float]) -> BBox:
    # PyMuPDF gives (x0, y0, x1, y1) tuples; convert to our BBox model.
    return BBox(x0=t[0], y0=t[1], x1=t[2], y1=t[3])


def _raw_blocks(page: pymupdf.Page) -> tuple[list[_Blk], list[BBox]]:
    """Step 1: read every text block (with per-line text, bbox, font size, direction) and every image box."""
    # PyMuPDF's richest text output: blocks -> lines -> spans. get_text() is typed as str | list | dict,
    # so tell the type checker which one "dict" mode returns.
    d = cast(TextDict, page.get_text("dict"))
    blocks: list[_Blk] = []
    images: list[BBox] = []
    seen: set[tuple[tuple[str, ...], tuple[int, ...]]] = set()
    for b in d["blocks"]:
        if b["type"] == 1:      # type 1 = image block (product photography)
            images.append(_bb(b["bbox"]))
            continue
        lines: list[TextLine] = []
        sizes: list[float] = []
        line_sizes: list[float] = []
        horiz = True
        for l in b["lines"]:
            txt = "".join(s["text"] for s in l["spans"])
            if not txt.strip() and len(b["lines"]) > 1:
                continue        # drop blank lines inside multi-line blocks
            lines.append(TextLine(text=txt, bbox=_bb(l["bbox"])))
            # Font size of the visible characters; fall back to all spans so a lone space glyph
            # still gets a size (otherwise curved text breaks at every space).
            ls: list[float] = [s["size"] for s in l["spans"] if s["text"].strip()] or [s["size"] for s in l["spans"]]
            line_sizes.append(max(ls) if ls else 0.0)
            sizes.extend(ls)
            dx, dy = l["dir"]   # writing direction vector; (1, 0) = normal left-to-right
            if abs(dy) > 0.05:
                horiz = False
        if not lines:
            continue
        key = (tuple(l.text for l in lines), tuple(round(v) for v in _bb(b["bbox"]).model_dump().values()))
        if key in seen:  # identical overprinted copies (curved headlines are often printed 5x for effects)
            continue
        seen.add(key)
        size = max(sizes) if sizes else 0.0
        blk = _Blk(lines=lines, size=size, horizontal=horiz, extra={"line_sizes": line_sizes})
        blk.single_glyph = len(lines) == 1 and len(lines[0].text.strip()) <= 1
        blocks.append(blk)
    return blocks, images


def _split_dieline(blocks: list[_Blk]) -> list[_Blk]:
    """Step 2: pull dieline/printer marks out line by line, so mixed blocks don't pollute artwork copy.
    (PyMuPDF sometimes puts "Left panel" and a plate code in the same block as real text.)"""
    out: list[_Blk] = []
    for b in blocks:
        if b.single_glyph:
            out.append(b)
            continue
        keep: list[TextLine] = []
        keep_sizes: list[float] = []
        marks: list[tuple[TextLine, float]] = []
        lsz = b.extra.get("line_sizes") or [b.size] * len(b.lines)
        for l, sz in zip(b.lines, lsz):
            t = l.text.strip()
            if DIELINE_RE.match(t) or sz <= TINY_FONT:
                marks.append((l, sz))           # production mark -> becomes its own kind="dieline" element
            else:
                keep.append(l)
                keep_sizes.append(sz)
        for m, sz in marks:
            out.append(_Blk(lines=[m], size=sz, horizontal=b.horizontal, kind="dieline"))
        if keep:
            out.append(_Blk(lines=keep, size=max(keep_sizes), horizontal=b.horizontal,
                            extra={"line_sizes": keep_sizes}))
    return out


def _merge_glyph_runs(blocks: list[_Blk]) -> list[_Blk]:
    """Step 3: curved / path text arrives one glyph per block; chain neighbouring glyphs into words.
    e.g. 'P','A','C','K','E','D',' ','W',... -> 'PACKED WITH GOODNESS'."""
    out: list[_Blk] = []
    run: list[_Blk] = []                    # glyphs collected for the word/phrase being built

    def flush() -> None:
        # Close the current run: one glyph stays as-is, several become one merged block.
        if not run:
            return
        if len(run) == 1:
            out.append(run[0])
        else:
            m = _Blk(lines=[l for g in run for l in g.lines], size=max(g.size for g in run),
                     horizontal=False, single_glyph=True)
            out.append(m)
        run.clear()

    for b in blocks:
        if b.single_glyph and b.kind == "text":
            if run:
                prev = run[-1]
                # Same font size and the next glyph is within ~2.5 letter-heights -> same word.
                dist = ((prev.bbox.cx - b.bbox.cx) ** 2 + (prev.bbox.cy - b.bbox.cy) ** 2) ** 0.5
                if abs(prev.size - b.size) <= 1.0 and dist <= 2.5 * max(b.size, 1):
                    run.append(b)
                    continue
                flush()
            run.append(b)
        else:
            flush()
            out.append(b)
    flush()
    # glyph runs can be emitted several times (overprint); dedupe on text+bbox
    seen: set[tuple[str, str, int, int]] = set()
    uniq: list[_Blk] = []
    for b in out:
        k = (b.kind, b.text, round(b.bbox.x0), round(b.bbox.y0))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(b)
    return uniq


def _merge_stacked(blocks: list[_Blk]) -> list[_Blk]:
    """Step 4: join vertically stacked blocks of the same style (multi-line taglines, badges).
    Without this, "Start tapping, swishing & shaking" and "your tail fins!" would be two elements
    and the email's full tagline would match neither."""
    items = [b for b in blocks]
    changed = True
    while changed:                          # repeat until no more merges (3-line copy needs 2 passes)
        changed = False
        items.sort(key=lambda b: (round(b.bbox.y0), b.bbox.x0))   # top-to-bottom, left-to-right
        for i, a in enumerate(items):
            if a.kind != "text" or a.single_glyph:
                continue
            for j in range(i + 1, len(items)):
                c = items[j]
                # Only merge same-style text: same font size and same orientation.
                if c.kind != "text" or c.single_glyph or abs(a.size - c.size) > 0.5:
                    continue
                if a.horizontal != c.horizontal:
                    continue
                ab, cb = a.bbox, c.bbox
                gap = cb.y0 - ab.y1         # vertical gap; slightly negative = boxes overlap (tight leading)
                if not (-0.5 * max(a.size, 1) <= gap <= 0.8 * max(a.size, 1)):
                    continue
                ov = min(ab.x1, cb.x1) - max(ab.x0, cb.x0)   # horizontal overlap = same column
                if ov <= 0.3 * min(ab.x1 - ab.x0, cb.x1 - cb.x0):
                    continue
                a.lines = a.lines + c.lines
                items.pop(j)
                changed = True
                break
            if changed:
                break
    return items


# ---------------------------------------------------------------- non-text elements
def _detect_barcodes(page: pymupdf.Page) -> list[BBox]:
    """A barcode drawn as vectors = many thin filled rectangles of similar height, side by side.
    Returns one bbox per barcode found (the bars only; human-readable digits are usually outlined)."""
    bars: list[pymupdf.Rect] = []
    pr = page.rect
    for d in page.get_drawings():
        r = d["rect"]
        if d.get("fill") is None or not pr.contains(r):
            continue                         # only filled shapes inside the visible page
        if r.width < 4 and 15 <= r.height <= 90:
            bars.append(r)                   # thin and tall enough to be a bar
    groups: list[list[pymupdf.Rect]] = []
    for r in sorted(bars, key=lambda r: r.x0):
        for g in groups:
            last = g[-1]
            vov = min(last.y1, r.y1) - max(last.y0, r.y0)   # vertical overlap with the previous bar
            if vov > 0.5 * min(last.height, r.height) and 0 <= r.x0 - last.x1 < 10:
                g.append(r)
                break
        else:
            groups.append([r])
    out: list[BBox] = []
    for g in groups:
        if len(g) >= 15:                     # a real EAN/UPC has ~30 bars; 15 avoids false hits on stripes
            out.append(BBox(x0=min(r.x0 for r in g), y0=min(r.y0 for r in g),
                            x1=max(r.x1 for r in g), y1=max(r.y1 for r in g)))
    return out


# ---------------------------------------------------------------- panels
def _segments(page: pymupdf.Page) -> tuple[list[HSeg], list[VSeg]]:
    """All long horizontal (hs) and vertical (vs) straight lines on the page: candidate fold/cut lines."""
    pr = page.rect
    hs: list[HSeg] = []
    vs: list[VSeg] = []
    for d in page.get_drawings():
        for it in d["items"]:
            if it[0] != "l":                 # "l" = straight line segment
                continue
            a, b = it[1], it[2]
            if abs(a.y - b.y) < 0.5 and abs(a.x - b.x) > 120 and 0 <= a.y <= pr.height:
                hs.append((round(a.y), max(0, min(a.x, b.x)), min(pr.width, max(a.x, b.x))))
            if abs(a.x - b.x) < 0.5 and abs(a.y - b.y) > 120 and 0 <= a.x <= pr.width:
                vs.append((round(a.x), max(0, min(a.y, b.y)), min(pr.height, max(a.y, b.y))))
    return hs, vs


def _coverage(segs: list[tuple[float, float]]) -> float:
    """Total length covered by a set of 1-D segments (overlaps counted once)."""
    if not segs:
        return 0.0
    segs = sorted(segs)
    total = 0.0
    cur_s, cur_e = segs[0]                     # current merged run
    for s, e in segs[1:]:
        if s > cur_e:                          # gap -> close the run, start a new one
            total += cur_e - cur_s
            cur_s, cur_e = s, e
        else:                                  # overlap/touching -> extend the run
            cur_e = max(cur_e, e)
    return total + (cur_e - cur_s)


def segment_panels(page: pymupdf.Page, page_no: int, marks: list[_Blk]) -> tuple[list[Panel], bool]:
    """Find fold lines that span the page; name panels from dieline labels. Returns (panels, confident).

    A flat carton dieline is a grid: horizontal folds across the whole width separate the top flaps,
    the main panel row and the bottom flaps; the segments along the bottom fold mark the column edges.
    """
    W, H = page.rect.width, page.rect.height
    hs, _ = _segments(page)
    by_y: dict[int, list[tuple[float, float]]] = {}
    for y, x0, x1 in hs:
        key = next((k for k in by_y if abs(k - y) <= 2), y)   # group lines within 2 pt of each other
        by_y.setdefault(key, []).append((x0, x1))
    # A fold line covers >= 85% of the page width (possibly as several touching segments).
    folds = sorted(y for y, s in by_y.items() if _coverage(s) >= 0.85 * W and 0.05 * H < y < 0.95 * H)
    # collapse near-duplicate fold lines (cut + crease drawn twice)
    rows_y: list[int] = []
    for y in folds:
        if not rows_y or y - rows_y[-1] > 20:
            rows_y.append(y)
    if len(rows_y) < 2:
        # No recognisable grid: one "unknown" panel for the whole page, and the caller adds a warning.
        return [Panel(name="unknown", page=page_no, bbox=BBox(x0=0, y0=0, x1=W, y1=H))], False
    bands = list(zip(rows_y, rows_y[1:]))
    top, bot = max(bands, key=lambda b: b[1] - b[0])          # the tallest band is the main panel row
    # columns: endpoints of the segments that tile the bottom fold
    bot_key = min(by_y, key=lambda k: abs(k - bot))
    xs = sorted({round(v) for s in by_y[bot_key] for v in s})
    cols: list[float] = []
    for x in xs:
        if not cols or x - cols[-1] > 20:
            cols.append(x)
    if cols[0] > 5:
        cols.insert(0, 0)
    if W - cols[-1] > 5:
        cols.append(W)

    labels = [(m.text, m.bbox) for m in marks if PANEL_LABEL_RE.match(m.text)]
    panels: list[Panel] = []
    names: list[str] = []
    for i in range(len(cols) - 1):
        x0, x1 = cols[i], cols[i + 1]
        cell = BBox(x0=x0, y0=top, x1=x1, y1=bot)
        # Which dieline labels ("Back panel", "Principal Display Panel") sit inside this column?
        found = [t for t, b in labels if x0 <= b.cx <= x1 and top <= b.cy <= bot]
        name, src = "unknown", "unknown"
        if any(re.match("principal", t, re.I) for t in found):
            name, src = "front", "dieline_label"               # PDP = front, by definition
        elif found:
            name, src = found[0].split()[0].lower(), "dieline_label"
        if x1 - x0 < 0.06 * W:
            name, src = "glue_flap", "heuristic"               # very narrow column = glue flap
        if name in names:
            name = f"{name}_{i}"                               # keep names unique
        names.append(name)
        panels.append(Panel(name=name, page=page_no, bbox=cell, label_source=src))
        # Everything above / below a main panel in the same column is that panel's flap.
        panels.append(Panel(name=f"top_flap_{name}", page=page_no, bbox=BBox(x0=x0, y0=0, x1=x1, y1=top),
                            label_source="heuristic"))
        panels.append(Panel(name=f"bottom_flap_{name}", page=page_no, bbox=BBox(x0=x0, y0=bot, x1=x1, y1=H),
                            label_source="heuristic"))
    confident = sum(1 for p in panels if p.label_source == "dieline_label") >= 2
    return panels, confident


def panel_of(b: BBox, panels: list[Panel]) -> str:
    """Name of the panel containing the centre of a box."""
    for p in panels:
        if p.bbox.x0 <= b.cx <= p.bbox.x1 and p.bbox.y0 <= b.cy <= p.bbox.y1:
            return p.name
    return "unknown"


# Order panels appear in the brief and in element IDs: front first (what shoppers see), then back, sides, flaps.
PANEL_ORDER = ["front", "back", "left", "right", "side", "top", "bottom", "base"]


def panel_rank(name: str) -> tuple[int, str]:
    """Sort key: main panels by PANEL_ORDER, then top flaps, then bottom flaps."""
    base = name.replace("top_flap_", "").replace("bottom_flap_", "")
    flap = 1 if name.startswith("top_flap_") else 2 if name.startswith("bottom_flap_") else 0
    idx = PANEL_ORDER.index(base) if base in PANEL_ORDER else len(PANEL_ORDER)
    return (flap * 100 + idx, name)


def panel_label(name: str) -> str:
    """Human wording for the brief: 'Back panel', 'Top flap (above Back panel)'.
    This is what the designer reads in the "Location on artwork" column."""
    if name.startswith("top_flap_"):
        return f"Top flap (above {panel_label(name[9:])})"
    if name.startswith("bottom_flap_"):
        return f"Bottom flap (below {panel_label(name[12:])})"
    if name == "glue_flap":
        return "Glue flap"
    if name == "unknown":
        return "Unlabelled area"
    return name.replace("_", " ").split()[0].capitalize() + " panel"


# ---------------------------------------------------------------- public API
def pdf_hash(path: Path) -> str:
    """Content hash of the PDF: cache key for extraction results and page renders."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def extract(pdf_path: str | Path, use_cache: bool = True) -> dict:
    """Main entry point. Returns
    {"elements": [...], "panels": [...], "pages": n, "page_sizes": [...], "warnings": [...], "hash": h}.
    Plain dicts (not models) so the result can be cached as JSON and sent over the API unchanged."""
    pdf_path = Path(pdf_path)
    h = pdf_hash(pdf_path)
    cache = CACHE_DIR / h / "extraction.json"
    if use_cache and cache.exists():
        return json.loads(cache.read_text())

    doc = pymupdf.open(pdf_path)
    elements: list[ArtworkElement] = []
    panels_all: list[Panel] = []
    warnings: list[str] = []
    sizes: list[dict[str, float]] = []
    for pno in range(doc.page_count):
        page = doc[pno]
        sizes.append({"width": page.rect.width, "height": page.rect.height})   # in PDF points
        raw, images = _raw_blocks(page)
        if sum(len(b.text) for b in raw) < 20:
            # Text converted to outlines -> nothing to read. OCR is out of scope for round 1, so warn.
            warnings.append(f"Page {pno + 1} has almost no live text (outlined?). Locations may be approximate; verify visually.")
        blocks = _merge_stacked(_merge_glyph_runs(_split_dieline(raw)))
        marks = [b for b in blocks if b.kind == "dieline"]
        panels, confident = segment_panels(page, pno + 1, marks)
        if not confident:
            warnings.append("Panel layout was not recognised with confidence; panel names may be approximate.")
        panels_all.extend(panels)

        page_elems: list[ArtworkElement] = []
        for b in blocks:
            text = b.text
            if not text:
                continue
            page_elems.append(ArtworkElement(
                id="", page=pno + 1, panel=panel_of(b.bbox, panels), kind=b.kind, text=text,
                search_text=normalize(text), bbox=b.bbox, lines=b.lines, font_size=round(b.size, 2)))
        seen_img: set[tuple[int, ...]] = set()
        for ib in images:
            k = tuple(round(v) for v in ib.model_dump().values())
            if k in seen_img:
                continue                     # same photo placed twice (clipping masks)
            seen_img.add(k)
            page_elems.append(ArtworkElement(id="", page=pno + 1, panel=panel_of(ib, panels), kind="image",
                                             text="[photograph / image]", bbox=ib, source="geometry"))
        for bb in _detect_barcodes(page):
            digits = ""
            # If the human-readable digits are live text just under the bars, attach them.
            for e in page_elems:
                if e.kind == "text" and re.fullmatch(r"[\d\s]{12,20}", e.text) and \
                        bb.x0 - 10 <= e.bbox.cx <= bb.x1 + 10 and bb.y0 - 5 <= e.bbox.cy <= bb.y1 + 20:
                    digits = re.sub(r"\s", "", e.text)
            page_elems.append(ArtworkElement(
                id="", page=pno + 1, panel=panel_of(bb, panels), kind="barcode",
                text=f"Barcode{(' ' + digits) if digits else ''} (graphic; human-readable digits not live text)",
                search_text="barcode upc ean gtin " + digits, bbox=bb, source="geometry", confidence=0.9))
        # Reading order: panel first, then top-to-bottom (5 pt bands), then left-to-right.
        page_elems.sort(key=lambda e: (panel_rank(e.panel), round(e.bbox.y0 / 5), e.bbox.x0))
        elements.extend(page_elems)

    # Stable IDs E001.. — the closed-world ID list every LLM call must choose from.
    for i, e in enumerate(elements, 1):
        e.id = f"E{i:03d}"

    out = {
        "hash": h,
        "pages": len(doc),
        "page_sizes": sizes,
        "elements": [e.model_dump() for e in elements],
        "panels": [p.model_dump() for p in panels_all],
        "warnings": warnings,
    }
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out


def render_page(pdf_path: str | Path, page_no: int, dpi: int = 150) -> Path:
    """PNG of one page for the artwork viewer (150 dpi) or crops/annotations. Cached on disk.
    UI scaling: pixel = point * dpi / 72."""
    pdf_path = Path(pdf_path)
    h = pdf_hash(pdf_path)
    out = CACHE_DIR / h / f"page{page_no}_{dpi}.png"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        doc = pymupdf.open(pdf_path)
        doc[page_no - 1].get_pixmap(dpi=dpi).save(out)
    return out


def load_elements(extraction: dict) -> list[ArtworkElement]:
    """Turn the cached/serialised dicts back into ArtworkElement models for the pipeline stages."""
    return [ArtworkElement(**e) for e in extraction["elements"]]
