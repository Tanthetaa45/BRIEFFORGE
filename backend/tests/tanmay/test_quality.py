"""
WHAT THIS FILE IS FOR
  Deterministic regression tests for the extraction + model quality fixes found by the evaluation set
  (data/eval/cases.yaml, `make eval`). Each test pins one behaviour with a fake model / synthetic carton:
    * extraction: rotated badge lines merge into one element ("NO ADDED SUGAR", "GMO FREE");
    * locator: an `add` is never "not found"; graphics (logos, marks) are searchable; a concept whose
      words are not printed ("organic certification") is located through its subject word;
    * assembly: copy and graphics get separate rows (a logo is redrawn, not retyped); all-caps artwork
      gets all-caps replacement copy; new copy is placed on the panel the email names; concept removal
      edits every mention, element removal ("…badge") removes the element and only flags other mentions;
    * rules: R-COPY-03 flags new content claims for substantiation; R-ING-08 asks the lab to confirm
      nutrition after a recipe change, but stays silent when R-ING-04 already handles a sweetener;
    * AI proposals: nutrition figures and proposals citing unknown changes are dropped; at most 3 kept.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. `make eval` measures the same behaviours against the live model.

ON THE FRONTEND
  Nothing visible; it guarantees the brief stays precise (no junk rows, right instructions).
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import config
from app.knowledge import units
from app.llm import gateway
from app.models import ArtworkElement, BBox, ElementKind, EmailChange, Locator
from app.pipeline.assemble import assemble
from app.pipeline.email_parser import Action, Theme
from app.pipeline.extract import extract, normalize
from app.pipeline.locator import locate
from app.pipeline.ripple import ripple


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(config, "LLM_CACHE_DIR", tmp_path)
    monkeypatch.setattr(config, "DEMO_OFFLINE", False)
    yield
    gateway.set_client(None)


def el(eid: str, text: str, panel: str = "back", y: float = 100, kind: ElementKind = "text",
       size: float = 8, extra: str = "") -> ArtworkElement:
    return ArtworkElement(id=eid, page=1, panel=panel, kind=kind, text=text, search_text=normalize(f"{text} {extra}"),
                          bbox=BBox(x0=10, y0=y, x1=200, y1=y + size), font_size=size,
                          source="vision" if kind == "graphic" else "pdf")


def chg(cid: str, theme: Theme, action: Action, target: str, old: str | None, new: str | None,
        quote: str = "q") -> EmailChange:
    return EmailChange(id=cid, theme=theme, action=action, target_description=target, old_value=old,
                       new_value=new, source_quote=quote, source_sentence_ids=["S1"])


def brief(changes: list[EmailChange], els: list[ArtworkElement]) -> list[Any]:
    locs = locate(changes, els)
    rows, _ = assemble(changes, locs, ripple(changes, locs, els, use_llm=False), [], {}, els)
    return rows


# ---------------------------------------------------------------- extraction
def test_rotated_badges_are_single_elements() -> None:
    texts = [e["text"] for e in extract(config.SAMPLES_DIR / "artwork.pdf")["elements"]]
    assert "NO ADDED SUGAR" in texts and "GMO FREE" in texts
    assert not {"NO ADDED", "SUGAR", "GMO", "FREE"} & set(texts)


# ---------------------------------------------------------------- locator
def test_add_is_never_not_found() -> None:
    loc = locate([chg("C1", "copy", "add", "flash on the front", None, "Now with more berries!")], [el("E1", "x")])[0]
    assert not loc.not_found and loc.element_ids == []


def test_graphics_are_locatable() -> None:
    els = [el("E1", "PRODUCED BY ACME FOODS"), el("E2", "Acme Logo", kind="graphic", panel="front", y=300)]
    loc = locate([chg("C1", "copy", "replace", "Brand name", "Acme", "Zenith")], els)[0]
    assert set(loc.element_ids) == {"E1", "E2"}


def test_concept_located_through_subject_word() -> None:
    els = [el("E1", "All our products are certified organic, GMO free."),
           el("E2", "USDA Organic Mark", kind="graphic", y=300),
           el("E3", "CERTIFIED VEGAN", kind="graphic", y=400)]
    def adjudicate(model: str, messages: list[dict[str, Any]], temperature: float) -> str:
        return json.dumps({"affected_ids": ["E1", "E2"], "reasons": {}, "uncertain": False})
    gateway.set_client(adjudicate)
    loc = locate([chg("C1", "copy", "remove", "organic certification", "organic certification", None)], els)[0]
    assert set(loc.element_ids) == {"E1", "E2"}                       # never the fuzzy "CERTIFIED VEGAN"


# ---------------------------------------------------------------- assembly
def test_copy_and_logo_get_separate_rows_and_caps_mirrored() -> None:
    els = [el("E1", "PRODUCED BY ACME FOODS"), el("E2", "Acme Logo", kind="graphic", panel="front", y=300)]
    rows = brief([chg("C1", "copy", "replace", "Brand name", "Acme", "Zenith")], els)
    text = next(r for r in rows if r.element_ids == ["E1"] and r.origin == "requested")
    logo = next(r for r in rows if r.element_ids == ["E2"])
    assert (text.current_value, text.new_value) == ("ACME", "ZENITH")
    assert logo.element == "Logo / mark (artwork)" and logo.new_value == "Update the artwork: Zenith"


def test_new_copy_placed_on_named_panel_with_claim_check() -> None:
    ch = chg("C1", "copy", "add", "flash", None, "Now with more berries!", quote="add a flash on the front")
    rows = brief([ch], [el("E1", "x")])
    flash = next(r for r in rows if r.origin == "requested")
    assert flash.location.startswith("Front panel") and flash.current_value == "(none on pack)"
    assert any(r.rule_id == "R-COPY-03" for r in rows)                 # "more" needs substantiation


def test_concept_removal_edits_every_mention() -> None:
    els = [el("E1", "All our products are certified organic, GMO free."),
           el("E2", "USDA Organic Mark", kind="graphic", y=300)]
    gateway.set_client(lambda m, msgs, t: json.dumps({"affected_ids": ["E1", "E2"], "uncertain": False}))
    rows = brief([chg("C1", "copy", "remove", "organic certification", "organic certification", None)], els)
    by = {r.element_ids[0]: r for r in rows}
    assert by["E1"].new_value == "All our products are GMO free."
    assert by["E2"].new_value == "Remove the mark"


def test_element_removal_removes_badge_and_only_flags_other_mentions() -> None:
    els = [el("E1", "GMO FREE", y=50), el("E2", "All our products are certified organic, GMO free.", y=300)]
    gateway.set_client(lambda m, msgs, t: json.dumps({"affected_ids": ["E1", "E2"], "uncertain": False}))
    rows = brief([chg("C1", "copy", "remove", "GMO free badge", "GMO free badge", None)], els)
    by = {r.element_ids[0]: r for r in rows}
    assert by["E1"].new_value == "REMOVE"
    assert "informational" in by["E2"].flags and "GMO free" in by["E2"].new_value


# ---------------------------------------------------------------- rules
def test_nutrition_confirm_for_recipe_change_but_not_with_sweetener() -> None:
    els = [el("E1", "INGREDIENTS: Oat Flakes (79%), Honey (2%)."), el("E2", "Nutrition Facts 8 servings", panel="left", y=300)]
    pct = [chg("C1", "recipe", "replace", "oat flakes percentage", "79%", "82%")]
    rows = ripple(pct, locate(pct, els), els, use_llm=False)
    assert any(r.rule_id == "R-ING-08" and r.current_value == "Nutrition Facts" for r in rows)
    sweet = [chg("C1", "recipe", "replace", "Honey", "honey", "date syrup")]
    assert not any(r.rule_id == "R-ING-08" for r in ripple(sweet, locate(sweet, els), els, use_llm=False))


# ---------------------------------------------------------------- AI proposal filters
def test_ai_proposals_filtered_and_capped() -> None:
    els = [el("E1", "480g"), el("E2", "Calories 166", panel="left", y=300)] + \
          [el(f"E{i}", f"Tagline {i}", panel="front", y=400 + 20 * i) for i in range(3, 9)]
    proposals = [{"element_id": "E2", "change_id": "C1", "why": "calories change", "evidence": "Calories 166"},
                 {"element_id": "E3", "change_id": "C9", "why": "x", "evidence": "Tagline 3"}] + \
                [{"element_id": f"E{i}", "change_id": "C1", "why": "copy may refer to size", "evidence": f"Tagline {i}"}
                 for i in range(4, 9)]
    gateway.set_client(lambda m, msgs, t: json.dumps({"proposals": proposals}))
    rows = ripple([chg("C1", "weight", "replace", "Net weight", "480 g", "600 g")],
                  [Locator(change_id="C1", element_ids=["E1"])], els)
    ai = [r for r in rows if r.origin == "ai_suggested"]
    assert len(ai) == 3                                               # capped
    assert not any(r.element_ids in (["E2"], ["E3"]) for r in ai)     # nutrition figure / unknown change dropped


# ---------------------------------------------------------------- found by the 15 real-artwork suite
# (data/eval/artworks/cases.yaml): US units, servings, compositions, multilingual and per-letter text.



def test_weight_statement_rewritten_in_every_unit() -> None:
    assert units.rewrite_weights("NET WT 1 LB 2 OZ (18 OZ) (510g)", 510, 567) == \
        ("NET WT 1 LB 2 OZ (18 OZ) (510g)", "NET WT 1 LB 4 OZ (20 OZ) (567g)")
    assert units.rewrite_weights("Net Wt. 360g (0.79 lb. or 12.70 oz.)", 360, 420) == \
        ("Net Wt. 360g (0.79 lb. or 12.70 oz.)", "Net Wt. 420g (0.93 lb. or 14.82 oz.)")
    assert units.rewrite_weights("18 OZ", 510.29, 600) == ("18 OZ", "21.16 OZ")   # a whole number never rounds silently
    assert units.weight_from_text("20 oz (567g)") == 567                    # the email's metric figure wins


def test_cheerios_style_requested_row() -> None:
    els = [el("E1", "NET WT 1 LB 2 OZ (18 OZ) (510g)")]
    rows = brief([chg("C1", "weight", "replace", "Net weight", "18 oz (510g)", "20 oz (567g)")], els)
    req = next(r for r in rows if r.origin == "requested")
    assert req.new_value == "NET WT 1 LB 4 OZ (20 OZ) (567g)"
    assert not any("566.99" in r.new_value or "20.00" in r.new_value for r in rows)


def test_serving_size_read_in_grams_and_skipped_when_email_sets_it() -> None:
    assert units.serving_grams("Serving Size 3 Scoops (approx. 12 grams)") == (12.0, True)
    assert units.serving_grams("Serving Size 2 Tablets") is None
    assert units.replace_servings("Servings Per Container About 30", 420, 13) == "Servings Per Container About 32"
    els = [el("E1", "Net Wt. 360g"), el("E2", "Serving Size 3 Scoops (approx. 12 grams) • Servings Per Container About 30", y=300)]
    w = chg("C1", "weight", "replace", "Net weight", "360g", "420g")
    rows = ripple([w], locate([w], els), els, use_llm=False)
    assert next(r for r in rows if r.rule_id == "R-WEIGHT-03").new_value == "Servings Per Container 35"
    both = [w, chg("C2", "other", "replace", "Servings per container", "about 30", "about 35")]
    assert not any(r.rule_id == "R-WEIGHT-03" for r in ripple(both, locate(both, els), els, use_llm=False))


def test_complementary_percentage() -> None:
    els = [el("E1", "ACTIVE INGREDIENT: Permethrin ..... 3.20% OTHER INGREDIENTS: ..... 96.80% TOTAL: ..... 100.00%")]
    ch = chg("C1", "recipe", "replace", "active ingredient", "3.20%", "3.50%")
    rows = ripple([ch], locate([ch], els), els, use_llm=False)
    pct = next(r for r in rows if r.rule_id == "R-PCT-01")
    assert (pct.current_value, pct.new_value) == ("96.80%", "96.50%")
    assert not any(r.rule_id == "R-ING-02" for r in rows)          # "contains 0.267 pounds" is no allergen statement


def test_two_edits_on_one_element_become_one_row() -> None:
    els = [el("E1", "DANGER-PELIGRO"), el("E2", "Keep out of reach of children", y=300)]
    gateway.set_client(lambda m, msgs, t: json.dumps({"affected_ids": ["E1"], "uncertain": False}))
    rows = brief([chg("C1", "copy", "replace", "signal word", "DANGER", "WARNING"),
                  chg("C2", "copy", "replace", "Spanish signal word", "PELIGRO", "AVISO")], els)
    req = [r for r in rows if r.origin == "requested"]
    assert len(req) == 1 and (req[0].current_value, req[0].new_value) == ("DANGER-PELIGRO", "WARNING-AVISO")


def test_flat_label_locations_and_wide_tracking() -> None:
    from app.pipeline.extract import _join_char_lines, panel_label, region_of
    assert panel_label(region_of(BBox(x0=10, y0=10, x1=50, y1=20), 600, 300)) == "Top-left area"
    assert panel_label(region_of(BBox(x0=280, y0=140, x1=320, y1=160), 600, 300)) == "Centre area"
    letters = [{"dir": (1.0, 0.0), "bbox": (10.0 * i, 0.0, 10.0 * i + 5, 9.0), "spans": [{"chars": [{"c": c}]}]}
               for i, c in enumerate("Fat Burner")]
    joined = _join_char_lines(letters)
    assert len(joined) == 1 and "".join(c["c"] for s in joined[0]["spans"] for c in s["chars"]) == "Fat Burner"


def test_translated_ingredient_list_gets_the_same_edit() -> None:
    els = [el("E1", "INGREDIENTS: DRIED POTATOES, VEGETABLE OIL (CORN AND/OR SUNFLOWER OIL), SALT."),
           el("E2", "INGREDIENTES: PAPAS SECAS, ACEITE VEGETAL (MAÍZ Y/O ACEITE DE GIRASOL), SAL.", y=300)]
    ch = chg("C1", "recipe", "remove", "sunflower oil", "sunflower oil", None)
    locs = [Locator(change_id="C1", element_ids=["E1"])]
    gateway.set_client(lambda m, msgs, t: json.dumps({"old_span": "ACEITE DE GIRASOL", "new_span": None, "certain": True}))
    row = next(r for r in ripple([ch], locs, els, use_llm=True) if r.rule_id == "R-ING-09")
    assert (row.element_ids, row.current_value, row.new_value) == (["E2"], "ACEITE DE GIRASOL", "REMOVE")
    # a span the model made up is never used as the current value
    for f in Path(config.LLM_CACHE_DIR).glob("*.json"):
        f.unlink()                                                  # same prompt: drop the cached first reply
    gateway.set_client(lambda m, msgs, t: json.dumps({"old_span": "ACEITE DE SOL", "certain": True}))
    row = next(r for r in ripple([ch], locs, els, use_llm=True) if r.rule_id == "R-ING-09")
    assert row.current_value == "INGREDIENTES" and "same change" in row.new_value


# ---------------------------------------------------------------- found by a live session (Prince, EN email / FR pack)
def test_decimal_comma_figure_is_found_and_rewritten_in_place() -> None:
    els = [el("E1", "Ingrédients: Céréale 50% (Farine de BLÉ 34,8%), sucre, cacao maigre en poudre 4,5%, sel.")]
    loc = locate([chg("C1", "recipe", "replace", "Cocoa powder percentage", "4.5%", "6.5%")], els)[0]
    assert list(loc.matched_text.values()) == ["cacao maigre en poudre 4,5%"]
    rows = brief([chg("C1", "recipe", "replace", "Cocoa powder percentage", "4.5%", "6.5%")], els)
    req = next(r for r in rows if r.origin == "requested")
    assert req.new_value == "cacao maigre en poudre 6,5%"               # the pack's decimal comma is kept
    assert req.element == "Ingredients — cocoa powder percentage"
    # a squashed "45%" never matches "4.5%"
    assert locate([chg("C1", "recipe", "replace", "x", "4.5%", "5%")], [el("E1", "Oats 45%, salt")])[0].not_found


def test_french_nutrition_panel_and_claim_words() -> None:
    els = [el("E1", "Ingrédients: sucre, huiles végétales (palme, colza), sel."),
           el("E2", "Information nutritionnelle", panel="left", y=300)]
    chs = [chg("C1", "recipe", "replace", "oil", "huiles végétales (palme, colza)", "huile de colza"),
           chg("C2", "copy", "add", "Front flash", None, "Sans huile de palme", quote='add a "Sans huile de palme" flash')]
    rows = ripple(chs, locate(chs, els), els, use_llm=False)
    assert any(r.rule_id == "R-ING-08" and r.current_value == "Information nutritionnelle" for r in rows)
    assert any(r.rule_id == "R-COPY-03" for r in rows)


def test_straight_quotes_in_the_email_raise_no_fidelity_question() -> None:
    from app.pipeline.conflicts import reconcile
    ch = chg("C1", "copy", "add", "Front flash", None, "Sans huile de palme", quote='add a "Sans huile de palme" flash')
    ks, _ = reconcile([ch], locate([ch], [el("E1", "x")]), [], [el("E1", "x")], {}, {})
    assert not any(k.kind == "text_fidelity" for k in ks)
    curly = chg("C1", "copy", "replace", "Tagline", "Old line", "New line", quote="new copy “New line”")
    ks, _ = reconcile([curly], locate([curly], [el("E1", "Old line")]), [], [el("E1", "Old line")], {}, {})
    assert next(k for k in ks if k.kind == "text_fidelity").evidence["email"] == "“New line”"
