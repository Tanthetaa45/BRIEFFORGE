"""
WHAT THIS FILE IS FOR
  All arithmetic in BriefForge: parsing weights out of text, grams -> ounces / lb-oz, the US
  net-weight statement, servings per container with label rounding, and copy-length checks.
  The LLM never does maths (models make arithmetic mistakes); it can only say "this must be
  recomputed", and these functions compute it. Heavily unit-tested in tests/test_units.py.

WHERE IT SITS IN THE WORKFLOW
  ripple.py  -> R-WEIGHT-02 (oz equivalent), R-WEIGHT-03 (servings), R-COPY-02 (copy length) call these
  verify.py  -> recomputes every numeric row independently; if the row disagrees, the value from
                here wins and the discrepancy is logged
  conflicts.py -> parse_weights() compares "from 480 g" in the email with the weight on the artwork

ON THE FRONTEND
  The numbers in the brief's "New value" column for weight rows, e.g.
  "NET WT 21.16 OZ (1 LB 5.2 OZ) 600g" and "about 7 servings per container", come from here.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

G_PER_OZ = 28.349523125     # exact by international definition of the avoirdupois ounce
G_PER_LB = 453.59237

# Grams per unit, for every unit spelling we accept.
_UNIT_G = {"g": 1.0, "gr": 1.0, "gram": 1.0, "grams": 1.0, "kg": 1000.0, "oz": G_PER_OZ, "lb": G_PER_LB, "lbs": G_PER_LB}

# A number followed by a weight unit: "480g", "480 g", "1,2 kg", "17 OZ". The look-behind stops
# matches inside longer tokens (e.g. the "2" in "E2g").
WEIGHT_RE = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*(kg|g|gr|grams?|oz|lbs?)\b", re.I)
# "1 lb 5.2 oz" style statements.
LB_OZ_RE = re.compile(r"(\d+)\s*lbs?\.?\s*(\d+(?:\.\d+)?)\s*oz", re.I)


@dataclass(frozen=True)
class Weight:
    """A weight found in text: value + unit + the raw matched string (so it can be replaced in place)."""
    value: float
    unit: str
    raw: str

    @property
    def grams(self) -> float:
        return self.value * _UNIT_G[self.unit.lower()]


def parse_weights(text: str) -> list[Weight]:
    """Every weight statement in a string, in order. '480g' -> Weight(480,'g')."""
    out = []
    for m in WEIGHT_RE.finditer(text):
        out.append(Weight(float(m.group(1).replace(",", ".")), m.group(2).lower(), m.group(0)))
    return out


def g_to_oz(grams: float) -> float:
    return grams / G_PER_OZ


def round_half_up(x: float, dp: int) -> float:
    # Label rounding is half-up (21.165 -> 21.17). Python's round() is banker's rounding, which is wrong here.
    q = 10 ** dp
    return math.floor(x * q + 0.5) / q


def oz_string(grams: float, dp: int = 2) -> str:
    """600 -> '21.16 oz'."""
    return f"{round_half_up(g_to_oz(grams), dp):.{dp}f} oz"


def lb_oz_string(grams: float, dp: int = 1) -> str | None:
    """600 -> '1 lb 5.2 oz'; None when under 1 lb."""
    oz = g_to_oz(grams)
    if oz < 16:
        return None
    lb = int(oz // 16)                       # whole pounds
    rem = round_half_up(oz - lb * 16, dp)    # leftover ounces
    if rem >= 16:                            # rounding pushed it to a full pound (e.g. 15.96 -> 16.0)
        lb, rem = lb + 1, 0.0
    return f"{lb} lb {rem:.{dp}f} oz"


def us_net_weight_statement(grams: float) -> str:
    """US dual declaration, e.g. 'NET WT 21.16 OZ (1 LB 5.2 OZ) 600 g'."""
    oz = oz_string(grams).upper()
    lbo = lb_oz_string(grams)
    mid = f" ({lbo.upper()})" if lbo else ""
    return f"NET WT {oz}{mid} {format_grams(grams)}"


def format_grams(grams: float, like: str | None = None) -> str:
    """Format a gram value mirroring an existing artwork style ('480g' -> '600g', '480 g' -> '600 g')."""
    num = f"{grams:g}"                       # 600.0 -> "600", 1.5 -> "1.5"
    if like is None:
        return f"{num} g"
    m = WEIGHT_RE.search(like)
    if not m:
        return f"{num} g"
    unit = m.group(2)
    # Keep the artwork's spacing between number and unit ("480g" stays tight, "480 g" keeps its space).
    sep = like[m.start(2) - 1] if m.start(2) > 0 and like[m.start(2) - 1].isspace() else ""
    return like[:m.start()] + f"{num}{sep}{unit}" + like[m.end():]


def servings(net_g: float, serving_g: float) -> float:
    """Raw servings per container, before label rounding."""
    if serving_g <= 0:
        raise ValueError("serving size must be positive")
    return net_g / serving_g


def round_servings(n: float) -> tuple[float, bool]:
    """Simplified FDA-style rounding (documented in ASSUMPTIONS.md):
    under 2 -> one decimal; 2–5 -> nearest 0.5; 5 and above -> nearest whole. Returns (rounded, is_exact)."""
    if n >= 5:
        r = float(round_half_up(n, 0))
    elif n >= 2:
        r = round_half_up(n * 2, 0) / 2
    else:
        r = round_half_up(n, 1)
    return r, abs(r - n) < 1e-9


def servings_string(net_g: float, serving_g: float, like: str | None = None) -> str:
    """'about 7 servings per container' (mirrors existing wording if given)."""
    r, exact = round_servings(servings(net_g, serving_g))
    num = f"{r:g}"
    phrase = f"{'' if exact else 'about '}{num} servings per container"
    if like:
        # Replace only the "N servings per container" phrase inside the existing line, keep the rest.
        m = re.search(r"(about\s+)?\d+(?:\.\d+)?\s+servings?\s+per\s+container", like, re.I)
        if m:
            return like[:m.start()] + phrase + like[m.end():].rstrip()
    return phrase


def pct_longer(old: str, new: str) -> float:
    """Relative length increase of new copy vs old copy (characters, whitespace collapsed)."""
    o = len(" ".join(old.split()))
    n = len(" ".join(new.split()))
    return (n - o) / o if o else 0.0


# ---------------------------------------------------------------- rewriting a printed weight statement
_TOKEN_RE = re.compile(
    r"(?P<lboz>(?<![\w.])(?P<lb>\d+)\s*lbs?\.?\s*(?P<oz>\d+(?:[.,]\d+)?)\s*oz)"     # 1 LB 2 OZ
    r"|(?P<single>(?<![\w.])(?P<num>\d+(?:[.,]\d+)?)\s*(?P<unit>kg|g|gr|grams?|oz|lbs?)\b)", re.I)


def _fmt_like(value: float, printed: str, inexact_dp: int = 2) -> str:
    """Format `value` with the printed number's decimals and decimal mark ('12.70' -> '14.82', '18' -> '20').
    A whole number on the artwork is kept whole only if the new value is whole too: 18 OZ -> 20.25 OZ,
    never '20 OZ' (a net quantity is never silently rounded to an integer)."""
    comma = "," in printed
    dp = len(re.split(r"[.,]", printed)[1]) if re.search(r"[.,]", printed) else 0
    shown = round_half_up(value, dp)
    if dp == 0 and abs(shown - value) > 0.005 + 1e-9:
        dp, shown = inexact_dp, round_half_up(value, inexact_dp)
    s = f"{shown:.{dp}f}"
    return s.replace(".", ",") if comma else s


def weight_from_text(text: str, prefer_metric: bool = True) -> float | None:
    """Grams stated in free text ('20 oz (567g)' -> 567: the metric figure wins when both are given)."""
    ws = parse_weights(text)
    if not ws:
        m = LB_OZ_RE.search(text)
        return int(m.group(1)) * G_PER_LB + float(m.group(2)) * G_PER_OZ if m else None
    metric = [w for w in ws if w.unit in ("g", "gr", "gram", "grams", "kg")]
    return (metric[0] if prefer_metric and metric else ws[0]).grams


def rewrite_weights(text: str, old_g: float, new_g: float, tol: float = 0.015,
                    units_only: tuple[str, ...] | None = None) -> tuple[str, str] | None:
    """Every weight in `text` equal to old_g (within `tol`, printed figures are rounded) rewritten to new_g
    in the SAME unit and format: 'NET WT 1 LB 2 OZ (18 OZ) (510g)' -> ('1 LB 2 OZ (18 OZ) (510g)',
    '1 LB 4 OZ (20 OZ) (567g)'). Returns (current span, new span) or None when nothing matches.
    `units_only` limits which units are rewritten (e.g. ('oz', 'lb') for the US-units rule)."""
    hits: list[tuple[int, int, str]] = []
    for m in _TOKEN_RE.finditer(text):
        if m.group("lboz"):
            grams = int(m.group("lb")) * G_PER_LB + float(m.group("oz").replace(",", ".")) * G_PER_OZ
            unit = "lboz"
        else:
            unit = m.group("unit").lower()
            grams = float(m.group("num").replace(",", ".")) * _UNIT_G[unit]
        family = {"lboz": "lb", "lbs": "lb", "gr": "g", "gram": "g", "grams": "g"}.get(unit, unit)
        if units_only is not None and family not in units_only:
            continue
        if abs(grams - old_g) > tol * old_g:
            continue
        raw = m.group(0)
        if unit == "lboz":
            total_oz = new_g / G_PER_OZ
            lb = int(total_oz // 16)
            rem = total_oz - lb * 16
            new_oz = _fmt_like(rem, m.group("oz"), inexact_dp=1)     # lb-oz convention: 1 decimal
            if float(new_oz.replace(",", ".")) >= 16:
                lb, new_oz = lb + 1, _fmt_like(0.0, m.group("oz"))
            new_raw = raw[:m.start("lb") - m.start()] + str(lb) + raw[m.end("lb") - m.start():m.start("oz") - m.start()] \
                + new_oz + raw[m.end("oz") - m.start():]
        else:
            new_raw = raw.replace(m.group("num"), _fmt_like(new_g / _UNIT_G[unit], m.group("num")), 1)
        hits.append((m.start(), m.end(), new_raw))
    if not hits:
        return None
    start, end = hits[0][0], hits[-1][1]
    label = re.search(r"net\s*(?:wt|weight|contents|quantity)\.?\s*:?\s*$", text[:start], re.I)
    if label:
        start = label.start()                       # keep "NET WT" with its figures: what the designer looks for
    # Close a bracket the span opened ("360g (0.79 lb. or 12.70 oz" + ".)").
    while text[start:end].count("(") > text[start:end].count(")"):
        nxt = text.find(")", end)
        if nxt < 0:
            break
        end = nxt + 1
    current = text[start:end]
    new, pos = [], start
    for s, e, rep in hits:
        new.append(text[pos:s] + rep)
        pos = e
    new.append(text[pos:end])
    return current, "".join(new)


_SERVING_GRAMS_RE = re.compile(r"serving\s+size\s*:?\s*([^•\n]{0,60}?)(\d+(?:[.,]\d+)?)\s*(g|grams?|ml)\b", re.I)
_SERVING_NUM_RE = re.compile(r"serving\s+size\s*:?\s*(\d+(?:[.,]\d+)?)\s*(g|grams?|ml)?\b", re.I)


def serving_grams(text: str) -> tuple[float, bool] | None:
    """Serving size in grams from a 'Serving size …' statement: (grams, unit_was_stated).
    '3 Scoops (approx. 12 grams)' -> (12, True); '1 cup (28g)' -> (28, True); 'Serving size 85' -> (85, False);
    '2 Tablets' -> None (a count, not a mass)."""
    m = _SERVING_GRAMS_RE.search(text)
    if m:
        return float(m.group(2).replace(",", ".")), True
    m = _SERVING_NUM_RE.search(text)
    if not m:
        return None
    after = text[m.end():m.end() + 12].strip().lower()
    if not m.group(2) and re.match(r"[a-z]", after):           # "2 Tablets", "3 scoops": a count
        return None
    return float(m.group(1).replace(",", ".")), bool(m.group(2))


_SERVINGS_LINE_RE = re.compile(
    r"(?:(?:about\s+)?\d+(?:[.,]\d+)?\s+servings?\s+per\s+(?:container|pack|package))"
    r"|(?:servings?\s+per\s+(?:container|pack|package)\s*:?\s*(?:about\s+)?\d+(?:[.,]\d+)?)", re.I)


def servings_line(text: str) -> str | None:
    """The printed servings statement in either word order ('8 servings per container' /
    'Servings Per Container About 30')."""
    m = _SERVINGS_LINE_RE.search(text)
    return m.group(0) if m else None


def replace_servings(line: str, net_g: float, serving_g: float) -> str:
    """Rewrite a printed servings statement for a new net weight, keeping its word order and case."""
    r, exact = round_servings(servings(net_g, serving_g))
    num = f"{r:g}"
    m = re.search(r"(about\s+)?(\d+(?:[.,]\d+)?)", line, re.I)
    if not m:
        return line
    # "about" only when the result is rounded; keep the artwork's own capitalisation of it.
    about = "" if exact else (m.group(1) or ("About " if line.istitle() else "about "))
    return line[:m.start()] + about + num + line[m.end():]


def decimal_variants(text: str) -> list[str]:
    """The text with its decimal marks as written, then swapped ('4.5%' -> ['4.5%', '4,5%']):
    an English email quoting a French pack (or the reverse) still finds the printed figure."""
    swapped = re.sub(r"(?<=\d)([.,])(?=\d)", lambda m: "," if m.group(1) == "." else ".", text)
    return [text] if swapped == text else [text, swapped]


def same_decimal_mark(value: str, like: str) -> str:
    """Write the decimals of `value` with the mark the artwork uses ('6.5%' like '4,5%' -> '6,5%')."""
    if re.search(r"\d,\d", like) and not re.search(r"\d\.\d", like):
        return re.sub(r"(?<=\d)\.(?=\d)", ",", value)
    if re.search(r"\d\.\d", like) and not re.search(r"\d,\d", like):
        return re.sub(r"(?<=\d),(?=\d)", ".", value)
    return value
