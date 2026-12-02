"""
WHAT THIS FILE IS FOR
  Keeps the shared fixture honest. sample_state.json must validate against models.py, cite only
  element IDs the extractor really produces, quote current values that really are on the artwork,
  fill all six columns, and give every question a default. If models.py or the extractor change,
  this fails until the fixture is regenerated.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest -> reads tests/fixtures/sample_state.json + runs extract() on the sample.
  Regenerate with: python -m tests.fixtures.build_sample_state

ON THE FRONTEND
  Nothing visible; the fixture it checks is the mock data the UI is built against.
"""
import json
from pathlib import Path
from typing import Any

import pytest

from app.models import BriefRow, Conflict, DoNotChange, EmailChange, ImpliedChange, Locator, Question, Sentence
from app.pipeline.extract import extract

FIXTURE = Path(__file__).parent / "fixtures" / "sample_state.json"
SAMPLE = Path(__file__).resolve().parents[2] / "data" / "samples" / "artwork.pdf"
pytestmark = pytest.mark.skipif(not SAMPLE.exists(), reason="sample artwork not downloaded")

INFORMATIONAL = ("(none on pack)", "Current barcode", "Carton sized for 480 g", "NO ADDED SUGAR")


@pytest.fixture(scope="module")
def state() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text())


@pytest.fixture(scope="module")
def elements() -> dict[str, dict[str, Any]]:
    return {e["id"]: e for e in extract(SAMPLE)["elements"]}


def test_validates_against_models(state: dict[str, Any]) -> None:
    for model, key in [(Sentence, "sentences"), (EmailChange, "changes"), (Locator, "locators"),
                       (ImpliedChange, "implied"), (Conflict, "conflicts"), (Question, "questions"),
                       (BriefRow, "rows"), (DoNotChange, "do_not_change")]:
        for item in state[key]:
            model(**item)


def test_quotes_are_substrings_of_email(state: dict[str, Any]) -> None:
    for c in state["changes"]:
        assert c["source_quote"] in state["email_text"]
    for s in state["sentences"]:
        assert state["email_text"][s["start"]:s["end"]] == s["text"]


def test_closed_world_ids(state: dict[str, Any], elements: dict[str, dict[str, Any]]) -> None:
    for key in ("locators", "implied", "conflicts", "rows", "do_not_change"):
        for item in state[key]:
            for eid in item["element_ids"]:
                assert eid in elements, f"{key}: unknown element {eid}"


def test_current_values_are_on_artwork(state: dict[str, Any], elements: dict[str, dict[str, Any]]) -> None:
    for r in state["rows"]:
        if r["current_value"] in INFORMATIONAL or not r["element_ids"]:
            continue
        joined = " ".join(elements[i]["text"] for i in r["element_ids"])
        assert r["current_value"] in joined, f"{r['id']}: '{r['current_value']}' not on artwork"


def test_six_columns_and_sources(state: dict[str, Any]) -> None:
    for r in state["rows"]:
        for col in ("element", "current_value", "new_value", "location", "reason", "source"):
            assert r[col], f"{r['id']} missing {col}"


def test_every_question_has_default(state: dict[str, Any]) -> None:
    assert len(state["questions"]) <= 6
    for q in state["questions"]:
        assert q["default"] and q["why_we_ask"]
