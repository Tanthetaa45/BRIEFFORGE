"""Deterministic artwork extraction (no LLM).

PDF -> ArtworkElement list with exact strings, bboxes, font sizes and panel labels.
Nothing here is specific to one artwork: it relies on generic carton-dieline structure
(fold lines, dieline label vocabulary) and falls back to 'unknown' instead of guessing.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from ..config import CACHE_DIR
from ..models import ArtworkElement, BBox, Panel, TextLine

# Printer / dieline annotation vocabulary. These are production marks, not artwork copy.
DIELINE_RE = re.compile(
    r"^(art\s+)?orientation$|^copy\s*free$|^(front|back|left|right|top|bottom|side|base)\s+panel$"
    r"|^principal\s+display\s+panel$|^gl\d+$|^(bleed|glue|glue\s+flap|dieline|trim|cut|crease|fold)$",
    re.I,
)
PANEL_LABEL_RE = re.compile(r"^(front|back|left|right|top|bottom|side|base)\s+panel$|^principal\s+display\s+panel$", re.I)
TINY_FONT = 3.0  # pt — registration / plate codes


# ---------------------------------------------------------------- normalisation
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                         " ": " ", "＆": "&"})


def normalize(text: str) -> str:
    """Search copy only: lowercase, unified quotes/dashes, '&'->'and', collapsed whitespace."""
    t = text.translate(_QUOTES).lower()
    t = t.replace("&", " and ")
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def squash(text: str) -> str:
    """Letter-spacing-proof copy: alphanumerics only."""
    return re.sub(r"[^a-z0-9%]", "", normalize(text))


def _clean_join(lines: list[str]) -> str:
    return re.sub(r"[ \t]+", " ", " ".join(l.strip() for l in lines if l.strip())).strip()


# ---------------------------------------------------------------- raw blocks
@dataclass
class _Blk:
    lines: list[TextLine]
    size: float
    horizontal: bool
    single_glyph: bool = False
    kind: str = "text"
    extra: dict = field(default_factory=dict)

    @property
    def bbox(self) -> BBox:
        b = self.lines[0].bbox
        for l in self.lines[1:]:
            b = b.union(l.bbox)
        return b

    @property
    def text(self) -> str:
        if self.single_glyph:
            return "".join(l.text for l in self.lines).strip()
        return _clean_join([l.text for l in self.lines])


def _bb(t) -> BBox:
    return BBox(x0=t[0], y0=t[1], x1=t[2], y1=t[3])


def _raw_blocks(page: pymupdf.Page) -> tuple[list[_Blk], list[BBox]]:
    d = page.get_text("dict")
    blocks: list[_Blk] = []
    images: list[BBox] = []
    seen: set = set()
    for b in d["blocks"]:
        if b["type"] == 1:
            images.append(_bb(b["bbox"]))
            continue
        lines: list[TextLine] = []
        sizes: list[float] = []
        line_sizes: list[float] = []
        horiz = True
        for l in b["lines"]:
            txt = "".join(s["text"] for s in l["spans"])
            if not txt.strip() and len(b["lines"]) > 1:
                continue
            lines.append(TextLine(text=txt, bbox=_bb(l["bbox"])))
            ls = [s["size"] for s in l["spans"] if s["text"].strip()] or [s["size"] for s in l["spans"]]
            line_sizes.append(max(ls) if ls else 0.0)
            sizes.extend(ls)
            dx, dy = l["dir"]
            if abs(dy) > 0.05:
                horiz = False
        if not lines:
            continue
        key = (tuple(l.text for l in lines), tuple(round(v) for v in _bb(b["bbox"]).model_dump().values()))
        if key in seen:  # identical overprinted copies (common for curved headlines)
            continue
        seen.add(key)
        size = max(sizes) if sizes else 0.0
        blk = _Blk(lines=lines, size=size, horizontal=horiz, extra={"line_sizes": line_sizes})
        blk.single_glyph = len(lines) == 1 and len(lines[0].text.strip()) <= 1
        blocks.append(blk)
    return blocks, images


def _split_dieline(blocks: list[_Blk]) -> list[_Blk]:
    """Pull dieline/printer marks out line by line, so mixed blocks don't pollute artwork copy."""
    out: list[_Blk] = []
    for b in blocks:
        if b.single_glyph:
            out.append(b)
            continue
        keep, keep_sizes, marks = [], [], []
        lsz = b.extra.get("line_sizes") or [b.size] * len(b.lines)
        for l, sz in zip(b.lines, lsz):
            t = l.text.strip()
            if DIELINE_RE.match(t) or sz <= TINY_FONT:
                marks.append((l, sz))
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
    """Curved / path text arrives one glyph per block; chain neighbouring glyphs into words."""
    out: list[_Blk] = []
    run: list[_Blk] = []

    def flush():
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
    seen, uniq = set(), []
    for b in out:
        k = (b.kind, b.text, round(b.bbox.x0), round(b.bbox.y0))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(b)
    return uniq


def _merge_stacked(blocks: list[_Blk]) -> list[_Blk]:
    """Join vertically stacked blocks of the same style (multi-line taglines, badges)."""
    items = [b for b in blocks]
    changed = True
    while changed:
        changed = False
        items.sort(key=lambda b: (round(b.bbox.y0), b.bbox.x0))
        for i, a in enumerate(items):
            if a.kind != "text" or a.single_glyph:
                continue
            for j in range(i + 1, len(items)):
                c = items[j]
                if c.kind != "text" or c.single_glyph or abs(a.size - c.size) > 0.5:
                    continue
                if a.horizontal != c.horizontal:
                    continue
                ab, cb = a.bbox, c.bbox
                gap = cb.y0 - ab.y1
                if not (-0.5 * max(a.size, 1) <= gap <= 0.8 * max(a.size, 1)):
                    continue
                ov = min(ab.x1, cb.x1) - max(ab.x0, cb.x0)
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
    bars = []
    pr = page.rect
    for d in page.get_drawings():
        r = d["rect"]
        if d.get("fill") is None or not pr.contains(r):
            continue
        if r.width < 4 and 15 <= r.height <= 90:
            bars.append(r)
    groups: list[list] = []
    for r in sorted(bars, key=lambda r: r.x0):
        for g in groups:
            last = g[-1]
            vov = min(last.y1, r.y1) - max(last.y0, r.y0)
            if vov > 0.5 * min(last.height, r.height) and 0 <= r.x0 - last.x1 < 10:
                g.append(r)
                break
        else:
            groups.append([r])
    out = []
    for g in groups:
        if len(g) >= 15:
            out.append(BBox(x0=min(r.x0 for r in g), y0=min(r.y0 for r in g),
                            x1=max(r.x1 for r in g), y1=max(r.y1 for r in g)))
    return out


# ---------------------------------------------------------------- panels
def _segments(page: pymupdf.Page):
    pr = page.rect
    hs, vs = [], []
    for d in page.get_drawings():
        for it in d["items"]:
            if it[0] != "l":
                continue
            a, b = it[1], it[2]
            if abs(a.y - b.y) < 0.5 and abs(a.x - b.x) > 120 and 0 <= a.y <= pr.height:
                hs.append((round(a.y), max(0, min(a.x, b.x)), min(pr.width, max(a.x, b.x))))
            if abs(a.x - b.x) < 0.5 and abs(a.y - b.y) > 120 and 0 <= a.x <= pr.width:
                vs.append((round(a.x), max(0, min(a.y, b.y)), min(pr.height, max(a.y, b.y))))
    return hs, vs


def _coverage(segs: list[tuple[float, float]]) -> float:
    segs = sorted(segs)
    total, cur_s, cur_e = 0.0, None, None
    for s, e in segs:
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += cur_e - cur_s
    return total


def segment_panels(page: pymupdf.Page, page_no: int, marks: list[_Blk]) -> tuple[list[Panel], bool]:
    """Find fold lines that span the page; name panels from dieline labels. Returns (panels, confident)."""
    W, H = page.rect.width, page.rect.height
    hs, _ = _segments(page)
    by_y: dict[int, list] = {}
    for y, x0, x1 in hs:
        key = next((k for k in by_y if abs(k - y) <= 2), y)
        by_y.setdefault(key, []).append((x0, x1))
    folds = sorted(y for y, s in by_y.items() if _coverage(s) >= 0.85 * W and 0.05 * H < y < 0.95 * H)
    # collapse near-duplicate fold lines (cut + crease drawn twice)
    rows_y: list[int] = []
    for y in folds:
        if not rows_y or y - rows_y[-1] > 20:
            rows_y.append(y)
    if len(rows_y) < 2:
        return [Panel(name="unknown", page=page_no, bbox=BBox(x0=0, y0=0, x1=W, y1=H))], False
    bands = list(zip(rows_y, rows_y[1:]))
    top, bot = max(bands, key=lambda b: b[1] - b[0])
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
        found = [t for t, b in labels if x0 <= b.cx <= x1 and top <= b.cy <= bot]
        name, src = "unknown", "unknown"
        if any(re.match("principal", t, re.I) for t in found):
            name, src = "front", "dieline_label"
        elif found:
            name, src = found[0].split()[0].lower(), "dieline_label"
        if x1 - x0 < 0.06 * W:
            name, src = "glue_flap", "heuristic"
        if name in names:
            name = f"{name}_{i}"
        names.append(name)
        panels.append(Panel(name=name, page=page_no, bbox=cell, label_source=src))
        panels.append(Panel(name=f"top_flap_{name}", page=page_no, bbox=BBox(x0=x0, y0=0, x1=x1, y1=top),
                            label_source="heuristic"))
        panels.append(Panel(name=f"bottom_flap_{name}", page=page_no, bbox=BBox(x0=x0, y0=bot, x1=x1, y1=H),
                            label_source="heuristic"))
    confident = sum(1 for p in panels if p.label_source == "dieline_label") >= 2
    return panels, confident


def panel_of(b: BBox, panels: list[Panel]) -> str:
    for p in panels:
        if p.bbox.x0 <= b.cx <= p.bbox.x1 and p.bbox.y0 <= b.cy <= p.bbox.y1:
            return p.name
    return "unknown"


PANEL_ORDER = ["front", "back", "left", "right", "side", "top", "bottom", "base"]


def panel_rank(name: str) -> tuple[int, str]:
    base = name.replace("top_flap_", "").replace("bottom_flap_", "")
    flap = 1 if name.startswith("top_flap_") else 2 if name.startswith("bottom_flap_") else 0
    idx = PANEL_ORDER.index(base) if base in PANEL_ORDER else len(PANEL_ORDER)
    return (flap * 100 + idx, name)


def panel_label(name: str) -> str:
    """Human wording for the brief: 'Back panel', 'Top flap above Front panel'."""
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
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def extract(pdf_path: str | Path, use_cache: bool = True) -> dict:
    """Returns {"elements": [...], "panels": [...], "pages": n, "page_sizes": [...], "warnings": [...], "hash": h}."""
    pdf_path = Path(pdf_path)
    h = pdf_hash(pdf_path)
    cache = CACHE_DIR / h / "extraction.json"
    if use_cache and cache.exists():
        return json.loads(cache.read_text())

    doc = pymupdf.open(pdf_path)
    elements: list[ArtworkElement] = []
    panels_all: list[Panel] = []
    warnings: list[str] = []
    sizes = []
    for pno, page in enumerate(doc):
        sizes.append({"width": page.rect.width, "height": page.rect.height})
        raw, images = _raw_blocks(page)
        if sum(len(b.text) for b in raw) < 20:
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
        seen_img = set()
        for ib in images:
            k = tuple(round(v) for v in ib.model_dump().values())
            if k in seen_img:
                continue
            seen_img.add(k)
            page_elems.append(ArtworkElement(id="", page=pno + 1, panel=panel_of(ib, panels), kind="image",
                                             text="[photograph / image]", bbox=ib, source="geometry"))
        for bb in _detect_barcodes(page):
            digits = ""
            for e in page_elems:
                if e.kind == "text" and re.fullmatch(r"[\d\s]{12,20}", e.text) and \
                        bb.x0 - 10 <= e.bbox.cx <= bb.x1 + 10 and bb.y0 - 5 <= e.bbox.cy <= bb.y1 + 20:
                    digits = re.sub(r"\s", "", e.text)
            page_elems.append(ArtworkElement(
                id="", page=pno + 1, panel=panel_of(bb, panels), kind="barcode",
                text=f"Barcode{(' ' + digits) if digits else ''} (graphic; human-readable digits not live text)",
                search_text="barcode upc ean gtin " + digits, bbox=bb, source="geometry", confidence=0.9))
        page_elems.sort(key=lambda e: (panel_rank(e.panel), round(e.bbox.y0 / 5), e.bbox.x0))
        elements.extend(page_elems)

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
    pdf_path = Path(pdf_path)
    h = pdf_hash(pdf_path)
    out = CACHE_DIR / h / f"page{page_no}_{dpi}.png"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        doc = pymupdf.open(pdf_path)
        doc[page_no - 1].get_pixmap(dpi=dpi).save(out)
    return out


def load_elements(extraction: dict) -> list[ArtworkElement]:
    return [ArtworkElement(**e) for e in extraction["elements"]]
