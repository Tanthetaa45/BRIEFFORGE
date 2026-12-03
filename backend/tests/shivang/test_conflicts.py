"""
WHAT THIS FILE IS FOR
  Tests pipeline/conflicts.py: the sample produces the expected conflicts (honey 9% vs 1% with its
  sheet cell, text fidelity, NO ADDED SUGAR claim) and the five rule-key questions with defaults;
  "from 454 g" raises a blocking value_mismatch — both with fixture locators and end to end through
  the real locator; not-found targets raise blocking conflicts; has_blocking() follows the answers.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards the graph's `reconcile` node and the questions pause.

ON THE FRONTEND
  Nothing visible; it guarantees the Conflicts and Questions tabs in Step 2 are right.

Owner: Shivang.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.models import ArtworkElement, EmailChange, ImpliedChange, Locator
from app.pipeline.conflicts import has_blocking, reconcile
from app.pipeline.locator import locate
from app.pipeline.extract import extract, load_elements
from app.pipeline.sheet import read_sheet

SAMPLE_PDF = Path(__file__).resolve().parents[3] / "data" / "samples" / "artwork.pdf"
SAMPLE_XLSX = Path(__file__).resolve().parents[3] / "data" / "samples" / "content_sheet.xlsx"
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_state.json"
pytestmark = pytest.mark.skipif(not SAMPLE_PDF.exists(), reason="sample files not downloaded")


SampleInputs = tuple[list[EmailChange], list[Locator], list[ImpliedChange], list[ArtworkElement], dict[str, Any]]


@pytest.fixture(scope="module")
def sample_inputs() -> SampleInputs:
    data = json.loads(FIXTURE.read_text())
    els = load_elements(extract(SAMPLE_PDF))
    changes = [EmailChange(**c) for c in data["changes"]]
    locs = [Locator(**l) for l in data["locators"]]
    implied = [ImpliedChange(**i) for i in data["implied"]]
    sheet = read_sheet(SAMPLE_XLSX)
    return changes, locs, implied, els, sheet


def test_sample_reconcile_produces_expected_conflicts_and_questions(sample_inputs: SampleInputs) -> None:
    changes, locs, implied, els, sheet = sample_inputs
    email = json.loads(FIXTURE.read_text())["email_text"]          # the curly-quoted new copy lives here
    conflicts, questions = reconcile(changes, locs, implied, els, sheet, {}, email)

    kinds = {c.kind for c in conflicts}
    assert {"sheet_vs_artwork", "text_fidelity", "claim_conflict"} <= kinds
    sheet_conf = next(c for c in conflicts if c.kind == "sheet_vs_artwork")
    assert sheet_conf.evidence["sheet_cell"] == "Content Sheet - US!B26"
    assert "9%" in sheet_conf.description and "1%" in sheet_conf.description

    assert 1 <= len(questions) <= 6
    qids = {q.id for q in questions}
    assert {"Q-SERVING", "Q-SUGARS", "Q-ING-POSITION", "Q-BARCODE", "Q-CARTON"} <= qids
    for q in questions:
        assert q.default and q.why_we_ask

    assert has_blocking(conflicts, questions, {}) is True

    # Answering blocking conflicts allows the pipeline to proceed even if optional questions are skipped.
    blocking_answers = {c.id: c.default_option for c in conflicts if c.blocking}
    assert has_blocking(conflicts, questions, blocking_answers) is False


def test_454g_mismatch_triggers_blocking_conflict(sample_inputs: SampleInputs) -> None:
    changes, locs, implied, els, sheet = sample_inputs
    edited = [c.model_copy(update={"old_value": "454 g"}) if c.id == "C1" else c for c in changes]
    conflicts, questions = reconcile(edited, locs, implied, els, sheet, {})

    vm = [c for c in conflicts if c.kind == "value_mismatch"]
    assert len(vm) == 1
    assert vm[0].blocking is True
    assert "454 g" in vm[0].description and "480g" in vm[0].description
    assert vm[0].default_option.startswith("Use artwork value")
    assert has_blocking(conflicts, questions, {}) is True


def test_not_found_triggers_blocking_conflict(sample_inputs: SampleInputs) -> None:
    changes, locs, implied, els, sheet = sample_inputs
    locs_nf = [
        Locator(change_id="C3", not_found=True) if l.change_id == "C3" else l
        for l in locs
    ]
    conflicts, questions = reconcile(changes, locs_nf, implied, els, sheet, {})
    nf = [c for c in conflicts if c.kind == "not_found"]
    assert len(nf) == 1 and nf[0].blocking is True
    assert has_blocking(conflicts, questions, {}) is True


def test_454g_end_to_end_through_real_locator(sample_inputs: SampleInputs) -> None:
    """The real locator (not fixture locators) must point "454 g" at the printed 480g, so reconcile
    reports value_mismatch rather than not_found."""
    changes, _, implied, els, sheet = sample_inputs
    edited = [c.model_copy(update={"old_value": "454 g"}) if c.id == "C1" else c for c in changes]
    locs = locate(edited, els)
    weight_loc = next(l for l in locs if l.change_id == "C1")
    assert not weight_loc.not_found and list(weight_loc.matched_text.values()) == ["480g"]
    assert weight_loc.confidence < 0.85                       # low confidence: the user confirms it
    conflicts, _ = reconcile(edited, locs, implied, els, sheet, {})
    kinds = [c.kind for c in conflicts if c.change_id == "C1"]
    assert "value_mismatch" in kinds and "not_found" not in kinds
