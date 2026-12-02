"""Content sheet XLSX -> {field: {value, cell}} for a fixed field list (net_weight, ingredients, allergens,
servings, serving_size, barcode, marketing_copy, sweeteners, claims, nutrition.*).

Owner: Shivang. Contract: docs/CONTRACTS.md. Spec: section 5.2 (content sheet).
"""
from __future__ import annotations

from pathlib import Path


def read_sheet(path: str | Path) -> dict[str, dict]:
    """e.g. {"ingredients": {"value": "INGREDIENTS: ...", "cell": "Content Sheet - US!B26"}, ...}"""
    raise NotImplementedError
