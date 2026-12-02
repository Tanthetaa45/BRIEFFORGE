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
