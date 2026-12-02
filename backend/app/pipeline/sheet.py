"""
WHAT THIS FILE IS FOR
  Reads the optional content-sheet XLSX (the brand's master copy) into a fixed set of fields
  (net weight, ingredients, allergens, servings, serving size, UPC, marketing copy, claims,
  nutrition values), each with its cell reference such as "Content Sheet - US!B26".

WHERE IT SITS IN THE WORKFLOW
  graph node `extract` (alongside the PDF) -> read_sheet() -> state.sheet
      -> conflicts.py compares sheet vs artwork vs email

ON THE FRONTEND
  Step 1: the optional third drop zone. Step 2: "Content sheet says" lines on conflict cards,
  with the cell reference, e.g. "Honey (9%) — Content Sheet - US!B26".

Owner: Shivang. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import openpyxl
from pydantic import BaseModel, Field

from .. import config
from ..llm import gateway
from .extract import normalize

log = logging.getLogger("briefforge.sheet")

# Ordered synonym rules: (canonical_field, priority, exact_or_substring_patterns)
# Higher priority wins if multiple rows map to the same canonical field.
_FIELD_PATTERNS: list[tuple[str, int, tuple[str, ...]]] = [
    ("net_weight", 2, ("package size / net weight", "net weight", "net wt", "net quantity")),
    ("net_weight", 1, ("portions selected", "weight")),
    ("ingredients", 2, ("ingredient list", "ingredients")),
    ("allergens", 2, ("allergen information", "allergen statement", "allergens")),
    ("servings", 2, ("number of servings per package", "servings per container", "servings")),
    ("serving_size", 2, ("serving size",)),
    ("upc", 2, ("upc / barcode", "upc", "barcode", "gtin", "ean")),
    ("marketing_copy", 2, ("marketing copy", "tagline", "brand copy")),
    ("claims", 2, ("front/back panel claims", "claims & certifications", "claims")),
    ("dietary", 2, ("dietary information", "dietary")),
    ("storage", 2, ("storage instructions", "storage")),
    ("sweetener", 2, ("nutritive sweetener", "sweetener")),
    ("product_name", 2, ("legal name / statement of identity", "product name")),
    ("brand", 2, ("brand",)),
]

_NUTRITION_HEADERS = ("nutrient composition", "nutrient", "nutrition values")
_NUTRITION_ROWS: dict[str, str] = {
    "calories": "nutrition_calories",
    "energy": "nutrition_calories",
    "total fat": "nutrition_total_fat",
    "fat": "nutrition_total_fat",
    "saturated fat": "nutrition_saturated_fat",
    "trans fat": "nutrition_trans_fat",
    "cholesterol": "nutrition_cholesterol",
    "sodium": "nutrition_sodium",
    "salt": "nutrition_salt",
    "total carbohydrate": "nutrition_total_carbohydrate",
    "carbohydrate": "nutrition_total_carbohydrate",
    "dietary fiber": "nutrition_dietary_fiber",
    "fiber": "nutrition_dietary_fiber",
    "total sugars": "nutrition_total_sugars",
    "sugars": "nutrition_total_sugars",
    "incl added sugars": "nutrition_added_sugars",
    "incl. added sugars": "nutrition_added_sugars",
    "added sugars": "nutrition_added_sugars",
    "protein": "nutrition_protein",
    "vitamin d": "nutrition_vitamin_d",
    "calcium": "nutrition_calcium",
    "iron": "nutrition_iron",
    "potassium": "nutrition_potassium",
}


class _SheetMapping(BaseModel):
    """Cell coordinate mapping suggested by the LLM for unusual XLSX layouts."""
    mapping: dict[str, str] = Field(default_factory=dict)


def _match_field(label: str) -> tuple[str, int] | None:
    norm = normalize(label)
    if not norm or len(norm) > 60:
        return None
    for field, prio, patterns in _FIELD_PATTERNS:
        for pat in patterns:
            if norm == pat or norm.startswith(pat + " ") or (len(pat) > 5 and pat in norm):
                return field, prio
    return None


def _llm_map_unknown_sheet(wb: openpyxl.Workbook) -> dict[str, dict[str, str]]:
    """Fallback for sheets whose column headers don't match known labels. Verifies every cell via openpyxl."""
    samples: dict[str, list[dict[str, str]]] = {}
    for name in wb.sheetnames:
        ws = wb[name]
        rows: list[dict[str, str]] = []
        for row in ws.iter_rows(max_row=60, max_col=8):
            for cell in row:
                if cell.value is not None and str(cell.value).strip():
                    rows.append({"cell": f"{name}!{cell.coordinate}", "text": str(cell.value).strip()[:120]})
        if rows:
            samples[name] = rows[:80]
    if not samples:
        return {}

    sys_prompt = (
        "Map cells from a packaging content sheet to canonical fields: "
        "net_weight, ingredients, allergens, servings, serving_size, upc, marketing_copy, claims, dietary. "
        'Return JSON: {"mapping": {"<field>": "<SheetName!CellCoord>"}}. Only cite coordinates from the input.'
    )
    try:
        res: _SheetMapping = gateway.complete_json(
            sys_prompt,
            json.dumps(samples, ensure_ascii=False),
            model=config.FAST_MODEL,
            schema=_SheetMapping,
            temperature=0.0,
        )
    except (gateway.LLMUnavailable, gateway.LLMBadOutput):
        return {}

    out: dict[str, dict[str, str]] = {}
    for field, ref in res.mapping.items():
        if "!" not in ref:
            continue
        sname, coord = ref.split("!", 1)
        if sname not in wb.sheetnames:
            continue
        try:
            val = wb[sname][coord].value
        except Exception:
            continue
        if val is not None and str(val).strip():
            out[field] = {"value": str(val).strip(), "cell": ref}
    return out


def read_sheet(path: str | Path) -> dict[str, dict]:
    """Read an XLSX content sheet into {field: {"value": ..., "cell": "Sheet!B26"}}."""
    p = Path(path)
    if not p.exists():
        return {}

    wb = openpyxl.load_workbook(p, data_only=True)
    result: dict[str, dict[str, Any]] = {}
    priorities: dict[str, int] = {}

    for sname in wb.sheetnames:
        ws = wb[sname]
        in_nutrition_table = False
        max_col = ws.max_column or 1

        for r_idx in range(1, (ws.max_row or 0) + 1):
            row_cells = [ws.cell(row=r_idx, column=c) for c in range(1, max_col + 1)]
            # Detect start of nutrition values table.
            first_val = str(row_cells[0].value or "").strip()
            first_norm = normalize(first_val)
            if any(h in first_norm for h in _NUTRITION_HEADERS):
                in_nutrition_table = True
                continue

            if in_nutrition_table:
                nut_key = _NUTRITION_ROWS.get(first_norm) or _NUTRITION_ROWS.get(first_norm.replace(".", ""))
                if nut_key and len(row_cells) >= 2 and row_cells[1].value is not None:
                    v = str(row_cells[1].value).strip()
                    if v and v.upper() != "N/A":
                        result[nut_key] = {"value": v, "cell": f"{sname}!{row_cells[1].coordinate}"}
                        continue

            # Generic key-value pairs across any adjacent (label, value) columns.
            for c_idx in range(len(row_cells) - 1):
                lbl_cell = row_cells[c_idx]
                val_cell = row_cells[c_idx + 1]
                if lbl_cell.value is None or val_cell.value is None:
                    continue
                lbl_str = str(lbl_cell.value).strip()
                val_str = re.sub(r"\s+", " ", str(val_cell.value).strip())
                if not lbl_str or not val_str or val_str.upper() == "N/A":
                    continue
                matched = _match_field(lbl_str)
                if matched is None:
                    continue
                field, prio = matched
                if prio >= priorities.get(field, 0):
                    priorities[field] = prio
                    result[field] = {"value": val_str, "cell": f"{sname}!{val_cell.coordinate}"}

    # Fallback to LLM column mapping if deterministic scan found fewer than 3 fields.
    if len(result) < 3:
        for k, v in _llm_map_unknown_sheet(wb).items():
            result.setdefault(k, v)

    return result
