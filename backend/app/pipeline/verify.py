"""
WHAT THIS FILE IS FOR
  The last gate before a row reaches the user. Deterministic checks on every BriefRow (spec 5.7):
    1. every element id exists — unknown ids are dropped; a row left with none is dropped (logged);
    2. the current value really is printed at those elements — a near-miss (case / spacing / quotes)
       is replaced by the exact printed text; otherwise the row is flagged `low_confidence`;
    3. numbers are recomputed with units.py (US net-weight statements, servings) — code wins, the
       row is flagged `recomputed`;
    4. new value differs from current unless the row is LEAVE EMPTY / a check / informational;
    5. no two value-changing rows give the same printed text different new values — both flagged
       `conflicting_rows` (instructions such as "confirm position" are not value changes);
    6. every row has a source.
  Rows are fixed or flagged, never silently hidden (except rows citing only non-existent elements).
  Confidence below CONF_LOW also gets the `low_confidence` flag (red in the UI).

WHERE IT SITS IN THE WORKFLOW
  graph node `verify`: rows (assemble.py) + elements (extract.py) -> verify() -> rows -> review interrupt

ON THE FRONTEND
  The red "low confidence" / amber "check this" chips and the flags on rows; it is why a row can
  never show a current value that is not really printed on the pack.

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import logging
import re

from .. import config
from ..knowledge import units
from ..models import ArtworkElement, BriefRow
from .extract import squash

log = logging.getLogger("briefforge.verify")

# Current values that are not artwork text by design (an addition, a missing element, the barcode graphic).
SENTINELS = {"(none on pack)", "(not found on artwork)", "Current barcode"}
# New values that are instructions to check something rather than a replacement value.
_CHECK_RE = re.compile(r"^(confirm|review|tbd|no change|check|leave empty|remove)\b|to confirm\)$", re.I)
_OZ_STATEMENT_RE = re.compile(r"NET WT\s+(\d+(?:\.\d+)?)\s*OZ(?:\s*\((\d+)\s*LB\s*(\d+(?:\.\d+)?)\s*OZ\))?", re.I)
_SERVINGS_REASON_RE = re.compile(r"(\d+(?:\.\d+)?)\s*g\s*÷\s*(\d+(?:\.\d+)?)\s*g\s*serving")


def _flag(row: BriefRow, flag: str, max_conf: float | None = None) -> None:
    if flag not in row.flags:
        row.flags.append(flag)
    if max_conf is not None:
        row.confidence = min(row.confidence, max_conf)


def is_check_row(row: BriefRow) -> bool:
    """True for rows that ask someone to check / keep / leave something rather than set a new value."""
    return "informational" in row.flags or bool(_CHECK_RE.search(row.new_value.strip()))


def _ground_current(row: BriefRow, by_id: dict[str, ArtworkElement]) -> None:
    """Check 2: the current value must be printed at the cited elements."""
    if row.current_value in SENTINELS or not row.element_ids:
        return
    texts = [by_id[i].text for i in row.element_ids]
    joined = " ".join(texts)
    parts = [p.strip() for p in row.current_value.split(" / ")]   # multi-occurrence rows join with " / "
    if all(p in joined for p in parts):
        return
    # Near-miss: same characters ignoring case, spacing and punctuation -> use the exact printed text.
    for t in texts:
        if squash(row.current_value) and squash(row.current_value) in squash(t):
            exact = _exact_slice(row.current_value, t)
            if exact:
                row.current_value = exact
                _flag(row, "current_value_corrected")
                return
    log.warning("%s: current value %r not found on %s", row.id, row.current_value, row.element_ids)
    row.current_value = " / ".join(dict.fromkeys(" ".join(t.split())[:120] for t in texts))
    _flag(row, "low_confidence", max_conf=0.5)
    _flag(row, "current_value_not_on_artwork")


def _exact_slice(needle: str, text: str) -> str | None:
    """The span of `text` whose letters/digits equal those of `needle` (case-insensitive)."""
    target = squash(needle)
    keep = [(i, c.lower()) for i, c in enumerate(text) if c.isalnum() or c == "%"]
    flat = "".join(c for _, c in keep)
    pos = flat.find(target)
    if pos < 0 or not target:
        return None
    return text[keep[pos][0]:keep[pos + len(target) - 1][0] + 1]


def _recompute(row: BriefRow) -> None:
    """Check 3: numbers come from units.py, never from text someone (or a model) typed."""
    m = _OZ_STATEMENT_RE.search(row.new_value)
    grams = units.parse_weights(row.new_value[m.end():] if m else "")
    if m and grams:
        g = grams[0].grams
        oz = units.oz_string(g).upper()
        lbo = units.lb_oz_string(g)
        expected = f"NET WT {oz}" + (f" ({lbo.upper()})" if m.group(2) is not None and lbo else "")
        if m.group(0).upper() != expected.upper():
            row.new_value = row.new_value[:m.start()] + expected + row.new_value[m.end():]
            _flag(row, "recomputed")
    s = _SERVINGS_REASON_RE.search(row.reason)
    if s and "servings per container" in row.new_value:
        expected_line = units.servings_string(float(s.group(1)), float(s.group(2)))
        if expected_line not in row.new_value:
            row.new_value = expected_line
            _flag(row, "recomputed")


def verify(rows: list[BriefRow], elements: list[ArtworkElement]) -> list[BriefRow]:
    """Return checked copies of the rows (input rows are not modified)."""
    by_id = {e.id: e for e in elements}
    out: list[BriefRow] = []
    for original in rows:
        row = original.model_copy(deep=True)

        # 1. ids exist
        known = [i for i in row.element_ids if i in by_id]
        if len(known) < len(row.element_ids):
            log.warning("%s: dropping unknown element ids %s", row.id, sorted(set(row.element_ids) - set(known)))
            if not known:
                continue                                   # nothing real left to point at
            row.element_ids = known
            _flag(row, "unknown_ids_dropped", max_conf=0.6)

        _ground_current(row, by_id)                        # 2. current value printed there
        _recompute(row)                                    # 3. numbers from code

        # 4. something actually changes
        if not is_check_row(row) and row.new_value.strip() == row.current_value.strip():
            _flag(row, "unchanged_value", max_conf=0.5)

        # 6. traceable
        if not row.source.strip():
            row.source = "Unknown — please review"
            _flag(row, "missing_source", max_conf=0.5)
        out.append(row)

    # 5. no two value-changing rows give the same printed text different new values
    seen: dict[tuple[tuple[str, ...], str], BriefRow] = {}
    for row in out:
        if is_check_row(row) or row.current_value in SENTINELS:
            continue
        key = (tuple(sorted(row.element_ids)), row.current_value)
        other = seen.get(key)
        if other is not None and other.new_value != row.new_value:
            for r in (row, other):
                _flag(r, "conflicting_rows", max_conf=0.5)
        seen.setdefault(key, row)

    for row in out:
        if row.confidence < config.CONF_LOW:
            _flag(row, "low_confidence")
    return out
