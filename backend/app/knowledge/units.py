"""All arithmetic lives here. The LLM never does maths; the verifier recomputes with these functions."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

G_PER_OZ = 28.349523125
G_PER_LB = 453.59237

_UNIT_G = {"g": 1.0, "gr": 1.0, "gram": 1.0, "grams": 1.0, "kg": 1000.0, "oz": G_PER_OZ, "lb": G_PER_LB, "lbs": G_PER_LB}

WEIGHT_RE = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*(kg|g|gr|grams?|oz|lbs?)\b", re.I)
LB_OZ_RE = re.compile(r"(\d+)\s*lbs?\.?\s*(\d+(?:\.\d+)?)\s*oz", re.I)


@dataclass(frozen=True)
class Weight:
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
    lb = int(oz // 16)
    rem = round_half_up(oz - lb * 16, dp)
    if rem >= 16:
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
    num = f"{grams:g}"
    if like is None:
        return f"{num} g"
    m = WEIGHT_RE.search(like)
    if not m:
        return f"{num} g"
    unit = m.group(2)
    sep = like[m.start(2) - 1] if m.start(2) > 0 and like[m.start(2) - 1].isspace() else ""
    return like[:m.start()] + f"{num}{sep}{unit}" + like[m.end():]


def servings(net_g: float, serving_g: float) -> float:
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
        m = re.search(r"(about\s+)?\d+(?:\.\d+)?\s+servings?\s+per\s+container", like, re.I)
        if m:
            return like[:m.start()] + phrase + like[m.end():].rstrip()
    return phrase


def pct_longer(old: str, new: str) -> float:
    """Relative length increase of new copy vs old copy (characters, whitespace collapsed)."""
    o = len(" ".join(old.split()))
    n = len(" ".join(new.split()))
    return (n - o) / o if o else 0.0
