"""
WHAT THIS FILE IS FOR
  Tests pipeline/ripple.py, the Ripple Engine:
    * on the real sample carton the rules reproduce the fixture's implied changes I1-I10 exactly;
    * weight rules fire on a weight change, ingredient rules on a sweetener change, nothing fires
      on an unrelated change (spec 10.2);
    * the user's answer (serving size) changes the computed servings; a weight decrease adds no
      carton row; an existing oz statement is recomputed instead of added;
    * removed-ingredient mentions, allergen updates, animal-derived ingredients vs vegan claims and
      long replacement copy are each detected on small synthetic cartons;
    * AI proposals obey the closed-world rules (real, uncovered id + verbatim evidence; numbers the
      model invents are replaced; confidence capped at 0.7) and the rules still run if the LLM is down.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards the stage that finds what the email forgot; its output becomes most
  of the brief's rows via assemble.py.

ON THE FRONTEND
  Nothing visible; it guarantees the blue "Implied" and purple "AI-suggested" rows are right.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import config
from app.llm import gateway
from app.models import ArtworkElement, BBox, ElementKind, EmailChange, ImpliedChange, Locator
from app.pipeline.email_parser import Action, Theme
from app.pipeline.extract import extract, load_elements, normalize
from app.pipeline.ripple import find_spaced, matching_rules, ripple

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_state.json"
SAMPLE = ROOT / "data" / "samples" / "artwork.pdf"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(config, "LLM_CACHE_DIR", tmp_path)
    monkeypatch.setattr(config, "DEMO_OFFLINE", False)
    yield
    gateway.set_client(None)


@pytest.fixture(scope="module")
def state() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text())


@pytest.fixture(scope="module")
def elements() -> list[ArtworkElement]:
    return load_elements(extract(SAMPLE))


def sample_inputs(state: dict[str, Any]) -> tuple[list[EmailChange], list[Locator]]:
    return [EmailChange(**c) for c in state["changes"]], [Locator(**l) for l in state["locators"]]


def key(i: ImpliedChange) -> tuple[Any, ...]:
    return (i.id, i.rule_id, i.trigger_change_id, tuple(i.element_ids), i.current_value, i.new_value,
            i.informational, i.needs_question)


# ---------------------------------------------------------------- synthetic cartons
def el(eid: str, text: str, panel: str = "back", y: float = 100, size: float = 8,
       kind: ElementKind = "text") -> ArtworkElement:
    return ArtworkElement(id=eid, page=1, panel=panel, kind=kind, text=text, search_text=normalize(text),
                          bbox=BBox(x0=10, y0=y, x1=200, y1=y + size), font_size=size)


def chg(cid: str, theme: Theme, old: str | None, new: str | None, action: Action = "replace") -> EmailChange:
    return EmailChange(id=cid, theme=theme, action=action, target_description=theme,
                       old_value=old, new_value=new, source_quote="q")


# ---------------------------------------------------------------- sample carton
def test_sample_rules_match_fixture(state: dict[str, Any], elements: list[ArtworkElement]) -> None:
    changes, locators = sample_inputs(state)
    got = ripple(changes, locators, elements, use_llm=False)
    expected = [ImpliedChange(**i) for i in state["implied"]]
    assert [key(i) for i in got] == [key(i) for i in expected]


def test_rule_families_fire_only_on_their_theme(state: dict[str, Any], elements: list[ArtworkElement]) -> None:
    changes, locators = sample_inputs(state)
    weight_only = ripple([changes[0]], locators, elements, use_llm=False)
    assert {i.rule_id for i in weight_only} == {"R-WEIGHT-02", "R-WEIGHT-03", "R-WEIGHT-05"}
    sweetener = ripple([changes[2]], locators, elements, use_llm=False)
    assert {"R-ING-01", "R-ING-04", "R-ING-06"} <= {i.rule_id for i in sweetener}
    assert not any(i.rule_id.startswith("R-WEIGHT") for i in sweetener)
    unrelated = chg("C9", "other", None, "new lot code format")
    assert ripple([unrelated], [], elements, use_llm=False) == []


def test_serving_size_answer_changes_servings(state: dict[str, Any], elements: list[ArtworkElement]) -> None:
    changes, locators = sample_inputs(state)
    rows = ripple([changes[0]], locators, elements, answers={"Q-SERVING": "40 g"}, use_llm=False)
    serving = next(r for r in rows if r.rule_id == "R-WEIGHT-03")
    assert serving.new_value == "15 servings per container"
    assert serving.needs_question is None            # answered: no longer waiting on the question


def test_weight_decrease_adds_no_carton_row() -> None:
    els = [el("E1", "Net wt 600g")]
    rows = ripple([chg("C1", "weight", "600 g", "480 g")], [Locator(change_id="C1", element_ids=["E1"])], els,
                  use_llm=False)
    assert "R-WEIGHT-05" not in {r.rule_id for r in rows}


def test_existing_oz_statement_is_recomputed_not_added() -> None:
    els = [el("E1", "480g"), el("E2", "NET WT 16.93 OZ (1 LB 0.9 OZ)", y=300)]
    rows = ripple([chg("C1", "weight", "480 g", "600 g")], [Locator(change_id="C1", element_ids=["E1"])], els,
                  use_llm=False)
    oz = next(r for r in rows if r.rule_id == "R-WEIGHT-02")
    assert oz.element_ids == ["E2"] and oz.current_value.startswith("NET WT 16.93 OZ")
    assert oz.current_value == "NET WT 16.93 OZ (1 LB 0.9 OZ)"
    assert oz.new_value == "NET WT 21.16 OZ (1 LB 5.2 OZ)"          # same shape, no duplicated metric part


def test_second_weight_occurrence_is_found() -> None:
    els = [el("E1", "480g"), el("E2", "Contents: 480 g", panel="front", y=500)]
    rows = ripple([chg("C1", "weight", "480 g", "600 g")], [Locator(change_id="C1", element_ids=["E1"])], els,
                  use_llm=False)
    extra = next(r for r in rows if r.rule_id == "R-WEIGHT-01")
    assert extra.element_ids == ["E2"] and extra.new_value == "600 g"


def test_removed_ingredient_mentioned_elsewhere() -> None:
    els = [el("E1", "INGREDIENTS: Oats, Honey (2%), Salt."), el("E2", "Made with real honey", panel="front", y=400)]
    rows = ripple([chg("C1", "recipe", "honey", "maple syrup")],
                  [Locator(change_id="C1", element_ids=["E1"])], els, use_llm=False)
    mention = next(r for r in rows if r.rule_id == "R-ING-03")
    assert mention.element_ids == ["E2"] and mention.current_value.lower() == "honey"


def test_new_allergen_updates_allergen_statement() -> None:
    els = [el("E1", "INGREDIENTS: Oats, Honey (2%)."), el("E2", "ALLERGEN INFORMATION: Contains oats.", y=300)]
    rows = ripple([chg("C1", "recipe", "honey", "almond butter")],
                  [Locator(change_id="C1", element_ids=["E1"])], els, use_llm=False)
    allergen = next(r for r in rows if r.rule_id == "R-ING-02")
    assert not allergen.informational and "almond" in allergen.new_value.lower()


def test_animal_ingredient_breaks_vegan_claim() -> None:
    els = [el("E1", "INGREDIENTS: Oats, Date Syrup."), el("E2", "Suitable for vegans", y=300)]
    rows = ripple([chg("C1", "recipe", "date syrup", "honey")],
                  [Locator(change_id="C1", element_ids=["E1"])], els, use_llm=False)
    diet = next(r for r in rows if r.rule_id == "R-ING-07")
    assert not diet.informational and diet.new_value == "Remove or revise the claim"


def test_much_longer_copy_flags_fit() -> None:
    old, new = "Crunchy mornings!", "Crunchy, wholesome mornings for the whole family, every single day!"
    rows = ripple([chg("C1", "copy", old, new)], [Locator(change_id="C1", element_ids=["E1"])],
                  [el("E1", old)], use_llm=False)
    assert "R-COPY-02" in {r.rule_id for r in rows}


def test_barcode_rule_matches_but_adds_no_row() -> None:
    bar = chg("C5", "barcode", None, None, action="leave_empty")
    assert "R-BAR-01" in {r.id for r in matching_rules(bar)}
    assert ripple([bar], [], [el("E1", "x")], use_llm=False) == []


def test_find_spaced_returns_exact_letter_spaced_text() -> None:
    assert find_spaced(r"sugars?\d+g", "of w h i c h s u g a r s 1 5 g") == "s u g a r s 1 5 g"


# ---------------------------------------------------------------- AI proposals
def propose(proposals: list[dict[str, Any]]) -> None:
    def fn(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        return json.dumps({"proposals": proposals})
    gateway.set_client(fn)


def test_ai_proposals_obey_closed_world_rules() -> None:
    els = [el("E1", "480g"), el("E2", "Perfect for 8 breakfasts", y=300), el("E3", "Family pack", y=400),
           el("E4", "Bake at home", y=500)]
    propose([
        {"element_id": "E2", "why": "Breakfast count depends on weight.", "proposed_new_value": "Perfect for 10 breakfasts",
         "evidence": "8 breakfasts"},                                            # invented number -> neutralised
        {"element_id": "E99", "why": "x", "evidence": "x"},                     # id does not exist
        {"element_id": "E1", "why": "x", "evidence": "480g"},                   # already covered by the locator
        {"element_id": "E3", "why": "x", "evidence": "jumbo pack"},             # evidence not on the element
        {"element_id": "E4", "why": "Baking claim may change.", "proposed_new_value": None, "evidence": "bake at home"},
    ])
    rows = ripple([chg("C1", "weight", "480 g", "600 g")], [Locator(change_id="C1", element_ids=["E1"])], els)
    ai = [r for r in rows if r.origin == "ai_suggested"]
    assert [r.element_ids for r in ai] == [["E2"], ["E4"]]
    assert ai[0].new_value == "Recompute — see reason" and ai[0].confidence == 0.5
    assert ai[1].current_value == "Bake at home"                                # exact characters from the artwork
    assert all(r.confidence <= 0.7 and r.rule_id == "LLM" for r in ai)
    assert [r.id for r in rows] == [f"I{i}" for i in range(1, len(rows) + 1)]


def test_rules_still_run_when_llm_is_down(state: dict[str, Any], elements: list[ArtworkElement],
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    changes, locators = sample_inputs(state)
    rows = ripple(changes, locators, elements, use_llm=True)
    assert len(rows) == len(state["implied"])
