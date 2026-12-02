"""The shared fixture is the contract between tracks. It must always:
  * validate against app/models.py,
  * cite only element IDs the extractor really produces,
  * quote current values that really are on the artwork (the verifier's core rule).
If this fails after a models.py or extractor change, regenerate:  python -m tests.fixtures.build_sample_state
"""
import json
from pathlib import Path

import pytest

from app.models import BriefRow, Conflict, DoNotChange, EmailChange, ImpliedChange, Locator, Question, Sentence
from app.pipeline.extract import extract

FIXTURE = Path(__file__).parent / "fixtures" / "sample_state.json"
SAMPLE = Path(__file__).resolve().parents[2] / "data" / "samples" / "artwork.pdf"
pytestmark = pytest.mark.skipif(not SAMPLE.exists(), reason="sample artwork not downloaded")

INFORMATIONAL = ("(none on pack)", "Current barcode", "Carton sized for 480 g", "NO ADDED SUGAR")


@pytest.fixture(scope="module")
def state():
    return json.loads(FIXTURE.read_text())


@pytest.fixture(scope="module")
def elements():
    return {e["id"]: e for e in extract(SAMPLE)["elements"]}


def test_validates_against_models(state):
    for model, key in [(Sentence, "sentences"), (EmailChange, "changes"), (Locator, "locators"),
                       (ImpliedChange, "implied"), (Conflict, "conflicts"), (Question, "questions"),
                       (BriefRow, "rows"), (DoNotChange, "do_not_change")]:
        for item in state[key]:
            model(**item)


def test_quotes_are_substrings_of_email(state):
    for c in state["changes"]:
        assert c["source_quote"] in state["email_text"]
    for s in state["sentences"]:
        assert state["email_text"][s["start"]:s["end"]] == s["text"]


def test_closed_world_ids(state, elements):
    for key in ("locators", "implied", "conflicts", "rows", "do_not_change"):
        for item in state[key]:
            for eid in item["element_ids"]:
                assert eid in elements, f"{key}: unknown element {eid}"


def test_current_values_are_on_artwork(state, elements):
    for r in state["rows"]:
        if r["current_value"] in INFORMATIONAL or not r["element_ids"]:
            continue
        joined = " ".join(elements[i]["text"] for i in r["element_ids"])
        assert r["current_value"] in joined, f"{r['id']}: '{r['current_value']}' not on artwork"


def test_six_columns_and_sources(state):
    for r in state["rows"]:
        for col in ("element", "current_value", "new_value", "location", "reason", "source"):
            assert r[col], f"{r['id']} missing {col}"


def test_every_question_has_default(state):
    assert len(state["questions"]) <= 6
    for q in state["questions"]:
        assert q["default"] and q["why_we_ask"]
