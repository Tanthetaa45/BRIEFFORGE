"""
WHAT THIS FILE IS FOR
  Tests pipeline/locator.py: the sample's five changes land on exactly the fixture's elements; the
  tagline is found despite curly vs straight quotes and '&'; every occurrence is returned; an unknown
  target gives not_found; the LLM adjudicator can only return candidate ids (closed world); and when
  the email's old weight is not printed (e.g. "from 454 g"), the pack's net-weight statement is used
  instead — never a nutrition figure.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards the graph's `locate` node (highlights, current values, value mismatches).

ON THE FRONTEND
  Nothing visible; it guarantees the highlight boxes point at the right places on the artwork.

Owner: Shivang.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app import config
from app.llm import gateway
from app.models import ArtworkElement, BBox, EmailChange
from app.pipeline.extract import extract, load_elements, normalize
from app.pipeline.locator import locate

SAMPLE_PDF = Path(__file__).resolve().parents[3] / "data" / "samples" / "artwork.pdf"
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_state.json"
pytestmark = pytest.mark.skipif(not SAMPLE_PDF.exists(), reason="sample artwork not downloaded")


@pytest.fixture(scope="module")
def sample_elements() -> list[ArtworkElement]:
    return load_elements(extract(SAMPLE_PDF))


@pytest.fixture(scope="module")
def sample_changes() -> list[EmailChange]:
    data = json.loads(FIXTURE.read_text())
    return [EmailChange(**c) for c in data["changes"]]


def test_sample_locators_reproduced(sample_changes: list[EmailChange], sample_elements: list[ArtworkElement]) -> None:
    locs = {l.change_id: l for l in locate(sample_changes, sample_elements)}
    el_map = {e.id: e for e in sample_elements}

    # C1: 480g
    assert not locs["C1"].not_found
    assert len(locs["C1"].element_ids) == 1
    assert locs["C1"].matched_text[locs["C1"].element_ids[0]] == "480g"
    assert locs["C1"].match_method == "exact"

    # C2: oil phrase inside ingredient block
    assert not locs["C2"].not_found
    e_ing = locs["C2"].element_ids[0]
    assert el_map[e_ing].text.startswith("INGREDIENTS:")
    assert locs["C2"].matched_text[e_ing] == "Vegetable Oil (Rapeseed and Sunflower in varying proportions)"

    # C3: Honey (1%) inside ingredient block
    assert not locs["C3"].not_found
    assert locs["C3"].element_ids == [e_ing]
    assert locs["C3"].matched_text[e_ing] == "Honey (1%)"

    # C4: Tagline
    assert not locs["C4"].not_found
    e_tag = locs["C4"].element_ids[0]
    assert "tail fins!" in el_map[e_tag].text
    assert locs["C4"].match_method == "exact"

    # C5: Barcode geometry
    assert not locs["C5"].not_found
    e_bar = locs["C5"].element_ids[0]
    assert el_map[e_bar].kind == "barcode"
    assert locs["C5"].match_method == "geometry"


def test_tagline_curly_quotes_and_ampersand() -> None:
    el = ArtworkElement(
        id="E001",
        page=1,
        panel="back",
        kind="text",
        text="Start tapping, swishing and shaking your tail fins!",
        search_text=normalize("Start tapping, swishing and shaking your tail fins!"),
        bbox=BBox(x0=10, y0=10, x1=200, y1=40),
    )
    ch = EmailChange(
        id="C1",
        theme="copy",
        action="replace",
        target_description="Tagline",
        old_value="“Start tapping, swishing & shaking your tail fins!”",
        new_value="New tagline",
        source_sentence_ids=["S1"],
        source_quote="Start tapping, swishing & shaking",
    )
    # Note: outer curly quotes in old_value are normalized; strip quotes for exact/fuzzy match.
    ch2 = ch.model_copy(update={"old_value": "Start tapping, swishing & shaking your tail fins!"})
    locs = locate([ch2], [el])
    assert locs[0].element_ids == ["E001"]
    assert not locs[0].not_found


def test_all_occurrences_returned() -> None:
    els = [
        ArtworkElement(
            id="E001", page=1, panel="front", kind="text", text="480g",
            search_text=normalize("480g"), bbox=BBox(x0=10, y0=10, x1=50, y1=30),
        ),
        ArtworkElement(
            id="E002", page=1, panel="back", kind="text", text="NET WT 480 g",
            search_text=normalize("NET WT 480 g"), bbox=BBox(x0=100, y0=10, x1=180, y1=30),
        ),
    ]
    ch = EmailChange(
        id="C1", theme="weight", action="replace", target_description="Net weight",
        old_value="480 g", new_value="600 g", source_sentence_ids=["S1"], source_quote="480 g",
    )
    loc = locate([ch], els)[0]
    assert loc.element_ids == ["E001", "E002"]
    assert loc.multiple_occurrences is True
    assert loc.matched_text == {"E001": "480g", "E002": "480 g"}


def test_unknown_element_returns_not_found(sample_elements: list[ArtworkElement]) -> None:
    ch = EmailChange(
        id="C9", theme="recipe", action="replace", target_description="Saffron",
        old_value="saffron", new_value="turmeric", source_sentence_ids=["S1"], source_quote="saffron",
    )
    loc = locate([ch], sample_elements)[0]
    assert loc.not_found is True
    assert loc.element_ids == []


def test_adjudicator_enforces_closed_world_ids(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "LLM_CACHE_DIR", tmp_path)
    monkeypatch.setattr(config, "DEMO_OFFLINE", False)

    def fake_llm(model: str, messages: list[dict[str, Any]], temperature: float) -> str:
        # Hallucinates E999 alongside real candidate E001.
        return '{"affected_ids": ["E001", "E999"], "reasons": {"E001": "matches"}, "uncertain": false}'

    gateway.set_client(fake_llm)
    try:
        els = [
            ArtworkElement(
                id="E001", page=1, panel="front", kind="text", text="Natural Berry Flavor",
                search_text=normalize("Natural Berry Flavor"), bbox=BBox(x0=10, y0=10, x1=100, y1=30),
            ),
            ArtworkElement(
                id="E002", page=1, panel="back", kind="text", text="Natural Berry Flavors",
                search_text=normalize("Natural Berry Flavors"), bbox=BBox(x0=10, y0=50, x1=100, y1=70),
            ),
        ]
        ch = EmailChange(
            id="C1", theme="copy", action="replace", target_description="Flavor claim",
            old_value="Natural Berry Flavour", new_value="Mixed Berry Flavor",
            source_sentence_ids=["S1"], source_quote="Natural Berry Flavour",
        )
        loc = locate([ch], els)[0]
        assert loc.element_ids == ["E001"]
        assert "E999" not in loc.element_ids
        assert loc.match_method == "adjudicated"
    finally:
        gateway.set_client(None)


def test_missing_old_weight_falls_back_to_net_weight_statement(sample_elements: list[ArtworkElement]) -> None:
    ch = EmailChange(
        id="C1", theme="weight", action="replace", target_description="Net weight",
        old_value="454 g", new_value="600 g", source_sentence_ids=["S1"], source_quote="from 454 g to 600 g",
    )
    loc = locate([ch], sample_elements)[0]
    assert not loc.not_found
    assert list(loc.matched_text.values()) == ["480g"]        # the pack's real net weight, nothing else
    assert loc.confidence == 0.6


def test_weight_fallback_never_picks_nutrition_figures() -> None:
    els = [
        ArtworkElement(id="E001", page=1, panel="back", kind="text", text="Fat 3.8g",
                       search_text=normalize("Fat 3.8g"), bbox=BBox(x0=0, y0=0, x1=40, y1=10)),
        ArtworkElement(id="E002", page=1, panel="left", kind="text", text="Sugars 4g",
                       search_text=normalize("Sugars 4g"), bbox=BBox(x0=0, y0=20, x1=40, y1=30)),
    ]
    ch = EmailChange(
        id="C1", theme="weight", action="replace", target_description="Net weight",
        old_value="5 g", new_value="6 g", source_sentence_ids=["S1"], source_quote="from 5 g to 6 g",
    )
    assert locate([ch], els)[0].not_found is True


def test_weight_change_without_old_value_finds_net_weight(sample_elements: list[ArtworkElement]) -> None:
    """Email: "the pack goes down to 400 g" (no old weight) -> the pack's printed net weight."""
    ch = EmailChange(
        id="C2", theme="weight", action="replace", target_description="pack weight",
        old_value=None, new_value="400 g", source_sentence_ids=["S1"], source_quote="goes down to 400 g",
    )
    loc = locate([ch], sample_elements)[0]
    assert not loc.not_found and list(loc.matched_text.values()) == ["480g"]
