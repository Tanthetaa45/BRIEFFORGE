"""
WHAT THIS FILE IS FOR
  Tests pipeline/verify.py, one check at a time (spec 5.7):
    * a made-up current value is replaced by the printed text and flagged low_confidence;
    * a near-miss (case / spacing) is corrected to the exact printed characters;
    * an unknown element id is dropped; a row citing only unknown ids is removed;
    * a wrong ounce statement or servings figure is recomputed by units.py (code wins);
    * a value-changing row that changes nothing is flagged; check / informational rows are not;
    * two value-changing rows giving the same printed text different values are both flagged,
      while "confirm"-style instruction rows on the same text are not;
    * a missing source is filled in and flagged; the input rows are never mutated;
    * the real sample brief passes untouched.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards the last gate before rows reach the reviewer.

ON THE FRONTEND
  Nothing visible; it guarantees the red / amber chips appear exactly when they should.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app import config
from app.models import ArtworkElement, BBox, BriefRow
from app.pipeline.extract import extract, load_elements, normalize
from app.pipeline.verify import verify

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_state.json"
ELS = [
    ArtworkElement(id="E1", page=1, panel="back", text="NET WT 480g", search_text=normalize("NET WT 480g"),
                   bbox=BBox(x0=0, y0=0, x1=50, y1=10)),
    ArtworkElement(id="E2", page=1, panel="back", text="INGREDIENTS: Oats, Honey (1%), Salt.",
                   search_text=normalize("INGREDIENTS: Oats, Honey (1%), Salt."), bbox=BBox(x0=0, y0=20, x1=90, y1=40)),
    ArtworkElement(id="E3", page=1, panel="left", text="8 servings per container Serving size 85",
                   search_text=normalize("8 servings per container Serving size 85"), bbox=BBox(x0=0, y0=50, x1=90, y1=60)),
]


def row(**kw: Any) -> BriefRow:
    base: dict[str, Any] = {"id": "R1", "origin": "requested", "element": "x", "current_value": "480g",
                            "new_value": "600g", "location": "Back panel, page 1", "element_ids": ["E1"],
                            "reason": "r", "source": "Email S1", "confidence": 0.95}
    base.update(kw)
    return BriefRow(**base)


def test_made_up_current_value_is_flagged() -> None:
    (r,) = verify([row(current_value="500g")], ELS)
    assert r.current_value == "NET WT 480g"                          # replaced by what is really printed
    assert {"low_confidence", "current_value_not_on_artwork"} <= set(r.flags) and r.confidence <= 0.5


def test_near_miss_is_corrected_to_exact_text() -> None:
    (r,) = verify([row(current_value="net wt 480 g", new_value="NET WT 600g")], ELS)
    assert r.current_value == "NET WT 480g" and "current_value_corrected" in r.flags
    assert "low_confidence" not in r.flags


def test_unknown_element_ids() -> None:
    (r,) = verify([row(element_ids=["E1", "E99"])], ELS)
    assert r.element_ids == ["E1"] and "unknown_ids_dropped" in r.flags
    assert verify([row(element_ids=["E99"])], ELS) == []             # nothing real left -> row removed


def test_numbers_are_recomputed_by_code() -> None:
    (oz,) = verify([row(current_value="(none on pack)", new_value="NET WT 22.00 OZ (1 LB 6.0 OZ) 600g")], ELS)
    assert oz.new_value == "NET WT 21.16 OZ (1 LB 5.2 OZ) 600g" and "recomputed" in oz.flags
    (sv,) = verify([row(element_ids=["E3"], current_value="8 servings per container",
                        new_value="about 9 servings per container",
                        reason="600 g ÷ 85 g serving = 7.06 servings.")], ELS)
    assert sv.new_value == "about 7 servings per container" and "recomputed" in sv.flags


def test_unchanged_value_flagged_but_not_check_rows() -> None:
    (same,) = verify([row(new_value="480g")], ELS)
    assert "unchanged_value" in same.flags
    (info,) = verify([row(new_value="No change expected — confirm", flags=["informational"])], ELS)
    assert "unchanged_value" not in info.flags


def test_conflicting_rows_flagged_but_instructions_exempt() -> None:
    a = row(id="R1", element_ids=["E2"], current_value="Honey (1%)", new_value="Date Syrup (1%)")
    b = row(id="R2", element_ids=["E2"], current_value="Honey (1%)", new_value="Maple Syrup (1%)")
    c = row(id="R3", element_ids=["E2"], current_value="Honey (1%)", new_value="Date Syrup (position and % to confirm)")
    out = {r.id: r for r in verify([a, b, c], ELS)}
    assert "conflicting_rows" in out["R1"].flags and "conflicting_rows" in out["R2"].flags
    assert "conflicting_rows" not in out["R3"].flags


def test_missing_source_and_inputs_untouched() -> None:
    original = row(source="  ")
    (r,) = verify([original], ELS)
    assert r.source == "Unknown — please review" and "missing_source" in r.flags
    assert original.source == "  " and original.flags == []          # input not mutated


def test_real_sample_brief_passes_untouched() -> None:
    state = json.loads(FIXTURE.read_text())
    els = load_elements(extract(config.SAMPLES_DIR / "artwork.pdf"))
    rows = [BriefRow(**r) for r in state["rows"]]
    checked = verify(rows, els)
    assert [(r.current_value, r.new_value, r.flags) for r in checked] == \
           [(r.current_value, r.new_value, r.flags) for r in rows]
