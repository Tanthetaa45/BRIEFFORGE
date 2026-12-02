"""
WHAT THIS FILE IS FOR
  Tests pipeline/assemble.py on the real sample (with Shivang's real locator and reconcile) and on
  small synthetic cartons:
    * the sample brief equals the golden fixture's 15 rows (current value, new value, elements);
    * every row has the six columns, ids R1..Rn, theme order, requested before implied;
    * the user's answers change the brief: Remove / Keep claim, trust content sheet (9%), skip or
      add a not-found change, same carton, barcode-pending marker; `default_applied` only when the
      answer equals the default;
    * one row per change lists every occurrence;
    * Do-Not-Change: every untouched element in exactly one group, barcode quiet zone always listed,
      neighbours of changed elements marked "do not move", a rejected row's elements come back.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards the stage that produces the brief the designer receives.

ON THE FRONTEND
  Nothing visible; it guarantees the Review table and the Do-Not-Change drawer are right.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app import config
from app.models import (ArtworkElement, BBox, BriefRow, Conflict, ElementKind, EmailChange, ImpliedChange,
                        Locator, Question)
from app.pipeline import conflicts as conflicts_mod
from app.pipeline import locator, ripple, sheet
from app.pipeline.assemble import NONE_ON_PACK, THEME_ORDER, assemble, do_not_change
from app.pipeline.extract import extract, load_elements, normalize

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_state.json"

Sample = tuple[list[EmailChange], list[Locator], list[ImpliedChange], list[Conflict], list[Question],
               list[ArtworkElement]]


@pytest.fixture(scope="module")
def sample() -> Sample:
    """The sample run through the REAL locator, ripple (rules only) and reconcile."""
    state = json.loads(FIXTURE.read_text())
    els = load_elements(extract(config.SAMPLES_DIR / "artwork.pdf"))
    changes = [EmailChange(**c) for c in state["changes"]]
    locs = locator.locate(changes, els)
    implied = ripple.ripple(changes, locs, els, use_llm=False)
    ks, qs = conflicts_mod.reconcile(changes, locs, implied, els,
                                     sheet.read_sheet(config.SAMPLES_DIR / "content_sheet.xlsx"), {})
    return changes, locs, implied, ks, qs, els


def build(sample: Sample, answers: dict[str, str] | None = None) -> tuple[list[BriefRow], Any]:
    changes, locs, implied, ks, qs, els = sample
    defaults = {q.id: q.default for q in qs}
    return assemble(changes, locs, implied, ks, answers or {}, els, defaults)


def row_where(rows: list[BriefRow], **kw: Any) -> BriefRow:
    return next(r for r in rows if all(getattr(r, k) == v for k, v in kw.items()))


# ---------------------------------------------------------------- the sample
def test_sample_brief_matches_golden_fixture(sample: Sample) -> None:
    rows, _ = build(sample)
    expected = {(r["current_value"], r["new_value"], tuple(r["element_ids"]))
                for r in json.loads(FIXTURE.read_text())["rows"]}
    assert {(r.current_value, r.new_value, tuple(r.element_ids)) for r in rows} == expected


def test_six_columns_ids_and_order(sample: Sample) -> None:
    rows, _ = build(sample)
    assert [r.id for r in rows] == [f"R{i}" for i in range(1, len(rows) + 1)]
    for r in rows:
        for col in (r.element, r.current_value, r.new_value, r.location, r.reason, r.source):
            assert col.strip()
    themes = [THEME_ORDER.index(r.theme) for r in rows]
    assert themes == sorted(themes)                               # weight, recipe, copy, barcode
    weight = [r for r in rows if r.theme == "weight"]
    assert weight[0].origin == "requested" and "informational" in weight[-1].flags


def test_add_row_has_nothing_printed_today(sample: Sample) -> None:
    rows, _ = build(sample)
    oz = row_where(rows, rule_id="R-WEIGHT-02")
    assert oz.current_value == NONE_ON_PACK and oz.new_value == "NET WT 21.16 OZ (1 LB 5.2 OZ) 600g"
    assert "computed from 600 g" in oz.source


# ---------------------------------------------------------------- answers change the brief
def test_claim_answers(sample: Sample) -> None:
    ks = sample[3]
    claim = next(k for k in ks if k.kind == "claim_conflict")
    rows, _ = build(sample, {claim.id: "Remove the claim"})
    r = row_where(rows, rule_id="R-ING-06")
    assert r.new_value == "REMOVE" and r.origin == "from_answer"
    rows, _ = build(sample, {claim.id: "Keep the claim"})
    assert "informational" in row_where(rows, rule_id="R-ING-06").flags


def test_trust_content_sheet_percentage(sample: Sample) -> None:
    ks = sample[3]
    sheet_k = next(k for k in ks if k.kind == "sheet_vs_artwork")
    rows, _ = build(sample, {sheet_k.id: "Trust content sheet (9%)"})
    honey = row_where(rows, current_value="Honey (1%)", origin="from_answer")
    assert honey.new_value == "Date Syrup (9%)" and "percentage_from_content_sheet" in honey.flags


def test_carton_and_barcode_answers(sample: Sample) -> None:
    rows, _ = build(sample, {"Q-CARTON": "Same carton", "Q-BARCODE": "Show 'barcode pending' marker"})
    assert row_where(rows, rule_id="R-WEIGHT-05").new_value == "No change — same carton"
    assert "pending" in row_where(rows, theme="barcode").new_value


def test_default_applied_only_for_default_answers(sample: Sample) -> None:
    rows, _ = build(sample, {"Q-SERVING": "85 g, round to 'about 7'", "Q-SUGARS": "I have the new values"})
    assert "default_applied" in row_where(rows, rule_id="R-WEIGHT-03").flags
    sugars = [r for r in rows if r.rule_id == "R-ING-04"]
    assert sugars and all("default_applied" not in r.flags and "values_pending_from_user" in r.flags for r in sugars)


# ---------------------------------------------------------------- synthetic cartons
def el(eid: str, text: str, panel: str = "back", y: float = 100, kind: ElementKind = "text",
       size: float = 8) -> ArtworkElement:
    return ArtworkElement(id=eid, page=1, panel=panel, kind=kind, text=text, search_text=normalize(text),
                          bbox=BBox(x0=10, y0=y, x1=200, y1=y + size), font_size=size)


def test_not_found_skip_or_add() -> None:
    ch = EmailChange(id="C1", theme="copy", action="replace", target_description="Slogan",
                     old_value="Old slogan", new_value="New slogan", source_quote="q", source_sentence_ids=["S1"])
    nf = Conflict(id="K1", change_id="C1", kind="not_found", description="x",
                  options=["Skip this change", "Point me to it in viewer", "Add as new element"],
                  default_option="Skip this change")
    loc = Locator(change_id="C1", not_found=True)
    els = [el("E1", "Something else")]
    assert assemble([ch], [loc], [], [nf], {}, els)[0] == []                       # default: skip
    rows, _ = assemble([ch], [loc], [], [nf], {"K1": "Add as new element"}, els)
    assert rows[0].current_value == NONE_ON_PACK and "not_found" in rows[0].flags


def test_one_row_lists_every_occurrence() -> None:
    els = [el("E1", "480g", panel="back"), el("E2", "Net wt 480 g", panel="front", y=400)]
    ch = EmailChange(id="C1", theme="weight", action="replace", target_description="Net weight",
                     old_value="480 g", new_value="600 g", source_quote="q", source_sentence_ids=["S1"])
    loc = Locator(change_id="C1", element_ids=["E1", "E2"], matched_text={"E1": "480g", "E2": "480 g"},
                  match_method="exact", confidence=0.97, multiple_occurrences=True)
    rows, _ = assemble([ch], [loc], [], [], {}, els)
    assert len(rows) == 1 and rows[0].element_ids == ["E1", "E2"]
    # the whole statement incl. its "Net wt" label is rewritten, so the designer finds it at a glance
    assert rows[0].current_value == "480g / Net wt 480 g" and rows[0].new_value == "600g / Net wt 600 g"
    assert "multiple_occurrences" in rows[0].flags
    assert "Back panel" in rows[0].location and "Front panel" in rows[0].location


def test_do_not_change_groups(sample: Sample) -> None:
    rows, dnc = build(sample)
    els = sample[5]
    ids = [i for g in dnc for i in g.element_ids]
    assert len(ids) == len(set(ids))                                             # exactly one group each
    touched = {i for r in rows for i in r.element_ids}
    untouched = {e.id for e in els if e.id not in touched}
    assert untouched <= set(ids)                                                 # nothing forgotten
    groups = {g.group: g for g in dnc}
    assert groups["Barcode quiet zone"].element_ids == [e.id for e in els if e.kind == "barcode"]
    assert "Adjacent to a change — do not move" in groups
    assert "PRODUCED BY DANCING FISH GRANOLA CO." in groups["Brand identity"].items


def test_rejected_row_returns_to_do_not_change(sample: Sample) -> None:
    rows, _ = build(sample)
    tagline = row_where(rows, theme="copy")
    tagline.status = "rejected"
    dnc = do_not_change(rows, sample[5])
    assert any(tagline.element_ids[0] in g.element_ids for g in dnc)


def test_weight_change_without_old_value_gets_full_weight_rows() -> None:
    """'The pack goes down to 400 g': requested row on the printed weight, oz row anchored and mirrored."""
    from app.pipeline import locator as loc_mod
    from app.pipeline import ripple as rip_mod
    els = [el("E1", "480g"), el("E2", "INGREDIENTS: Oats, Honey (1%).", y=300)]
    changes = [
        EmailChange(id="C1", theme="weight", action="replace", target_description="pack weight", old_value=None,
                    new_value="400 g", source_quote="goes down to 400 g", source_sentence_ids=["S1"]),
        EmailChange(id="C2", theme="recipe", action="remove", target_description="honey in Berry Crunch",
                    old_value="honey", new_value=None, source_quote="dropping the honey", source_sentence_ids=["S1"]),
    ]
    locs = loc_mod.locate(changes, els)
    rows, _ = assemble(changes, locs, rip_mod.ripple(changes, locs, els, use_llm=False), [], {}, els)
    weight = row_where(rows, origin="requested", theme="weight")
    assert (weight.element, weight.current_value, weight.new_value) == ("Net weight statement", "480g", "400g")
    oz = row_where(rows, rule_id="R-WEIGHT-02")
    assert oz.new_value == "NET WT 14.11 OZ 400g" and oz.location.startswith("Back panel")
    assert row_where(rows, origin="requested", theme="recipe").element == "Ingredients — honey"
