"""
WHAT THIS FILE IS FOR
  Tests pipeline/email_parser.py. A fake model stands in for Gemini, so every trust rule is checked
  deterministically and offline:
    * sentence splitting: exact offsets, the spec's S1-S5 for the sample, quotes never split,
      abbreviations, colons, blank lines;
    * the sample email parses to exactly the fixture's C1-C5;
    * quotes are grounded in the email (recovered when the model changes quote style/case,
      replaced by the sentence and down-weighted when invented);
    * invented numbers lower certainty; remove+replace merge; duplicates drop; action aliases;
      leave_empty never carries a value; theme is inferred when the model gives a junk theme.
  One optional LIVE test calls the real model on the sample (BRIEFFORGE_LIVE=1).

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards the first AI stage: everything downstream (locator, ripple,
  conflicts, the brief) starts from these changes.

ON THE FRONTEND
  Nothing visible; it guarantees the "Changes found" cards quote the email faithfully.
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import config
from app.llm import gateway
from app.models import EmailChange
from app.pipeline.email_parser import ground, parse_email, split_sentences

SAMPLE_EMAIL = (config.SAMPLES_DIR / "email.txt").read_text()
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_state.json"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fresh LLM cache per test and no real network unless a test opts in."""
    monkeypatch.setattr(config, "LLM_CACHE_DIR", tmp_path)
    monkeypatch.setattr(config, "DEMO_OFFLINE", False)
    yield
    gateway.set_client(None)


def reply_with(changes: list[dict[str, Any]]) -> None:
    """Make the fake model answer every call with this list of changes."""
    def fn(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        return json.dumps({"changes": changes})
    gateway.set_client(fn)


def change(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"theme": "other", "action": "replace", "target_description": "x",
                            "old_value": None, "new_value": None, "source_sentence_ids": [], "source_quote": ""}
    base.update(kw)
    return base


# ---------------------------------------------------------------- sentences
def test_sample_sentences_match_fixture() -> None:
    expected = json.loads(FIXTURE.read_text())["sentences"]
    assert [s.model_dump() for s in split_sentences(SAMPLE_EMAIL)] == expected


def test_offsets_are_exact() -> None:
    text = "  First one.  Second: third part!\n\nFourth? Yes."
    for s in split_sentences(text):
        assert text[s.start:s.end] == s.text


def test_quoted_punctuation_does_not_split() -> None:
    text = 'Remove "Stop! Go now." from the pack. Then add “Wow. Nice!” here.'
    assert [s.text for s in split_sentences(text)] == [
        'Remove "Stop! Go now." from the pack.', "Then add “Wow. Nice!” here."]


def test_abbreviations_do_not_split() -> None:
    text = "Use a sweetener, e.g. date syrup, instead. Done."
    assert len(split_sentences(text)) == 2


def test_decimal_numbers_do_not_split() -> None:
    assert len(split_sentences("Change it to 2.5 kg please.")) == 1


# ---------------------------------------------------------------- sample parse (fake model = good answer)
SAMPLE_REPLY: list[dict[str, Any]] = [
    change(theme="weight", target_description="Net weight", old_value="480 g", new_value="600 g",
           source_sentence_ids=["S1"], source_quote="moving Berry Crunch from 480 g to 600 g"),
    change(theme="recipe", target_description="Oil", new_value="sunflower oil only",
           source_sentence_ids=["S3"], source_quote="the oil is now sunflower oil only"),
    change(theme="recipe", target_description="Honey", old_value="honey", new_value="date syrup",
           source_sentence_ids=["S3"], source_quote="replacing the honey with date syrup"),
    change(theme="copy", target_description="Tagline",
           old_value="Start tapping, swishing & shaking your tail fins!",
           new_value="Berry good mornings start with a splash of crunch",
           source_sentence_ids=["S4"], source_quote='remove the line "Start tapping, swishing & shaking your tail fins!"'),
    change(theme="barcode", action="leave_empty", target_description="Barcode",
           source_sentence_ids=["S5"], source_quote="leave that empty for now"),
]


def test_sample_gives_fixture_changes() -> None:
    reply_with(SAMPLE_REPLY)
    _, changes = parse_email(SAMPLE_EMAIL)
    expected = [EmailChange(**c) for c in json.loads(FIXTURE.read_text())["changes"]]
    assert [(c.id, c.theme, c.action, c.new_value, c.source_sentence_ids) for c in changes] == \
           [(c.id, c.theme, c.action, c.new_value, c.source_sentence_ids) for c in expected]
    for c in changes:
        assert c.source_quote in SAMPLE_EMAIL
        assert c.certainty == 1.0


# ---------------------------------------------------------------- trust rules
def test_quote_with_wrong_quote_style_is_recovered_verbatim() -> None:
    # Model "fixed" the curly quotes to straight ones and changed the case.
    reply_with([change(theme="copy", new_value="berry good mornings start with a splash of crunch",
                       source_quote='new copy "berry good mornings start with a splash of crunch"')])
    _, (c,) = parse_email(SAMPLE_EMAIL)
    assert c.source_quote == "new copy “Berry good mornings start with a splash of crunch”"
    assert c.new_value == "Berry good mornings start with a splash of crunch"   # email's exact characters
    assert c.certainty == 1.0


def test_invented_quote_falls_back_to_sentence_and_is_downweighted() -> None:
    reply_with([change(theme="barcode", action="leave_empty", source_sentence_ids=["S5"],
                       source_quote="please keep the barcode blank")])          # not in the email
    sentences, (c,) = parse_email(SAMPLE_EMAIL)
    assert c.source_quote == sentences[4].text
    assert c.certainty == 0.6


def test_change_with_no_grounding_is_dropped() -> None:
    reply_with([change(new_value="free shipping", source_quote="add free shipping", source_sentence_ids=["S9"])])
    assert parse_email(SAMPLE_EMAIL)[1] == []


def test_invented_number_lowers_certainty() -> None:
    reply_with([change(theme="weight", old_value="480 g", new_value="650 g",
                       source_quote="from 480 g to 600 g")])
    _, (c,) = parse_email(SAMPLE_EMAIL)
    assert c.certainty == 0.5


def test_sentence_ids_come_from_quote_position_not_model() -> None:
    reply_with([change(theme="weight", new_value="600 g", source_quote="from 480 g to 600 g",
                       source_sentence_ids=["S4"])])                             # wrong id from model
    _, (c,) = parse_email(SAMPLE_EMAIL)
    assert c.source_sentence_ids == ["S1"]


def test_remove_and_replace_of_same_line_merge() -> None:
    tag = "Start tapping, swishing & shaking your tail fins!"
    reply_with([
        change(theme="copy", action="remove", old_value=tag, source_quote=f'remove the line "{tag}"'),
        change(theme="copy", old_value=tag, new_value="Berry good mornings start with a splash of crunch",
               source_quote="replacing it with new copy"),
    ])
    _, changes = parse_email(SAMPLE_EMAIL)
    assert [c.action for c in changes] == ["replace"]


def test_duplicates_are_dropped() -> None:
    dup = change(theme="weight", old_value="480 g", new_value="600 g", source_quote="from 480 g to 600 g")
    reply_with([dup, dict(dup)])
    assert len(parse_email(SAMPLE_EMAIL)[1]) == 1


def test_action_alias_and_unknown_action() -> None:
    reply_with([
        change(action="delete", old_value="honey", source_quote="replacing the honey"),
        change(action="teleport", source_quote="the oil is now"),
    ])
    _, changes = parse_email(SAMPLE_EMAIL)
    assert [c.action for c in changes] == ["remove"]


def test_leave_empty_never_has_a_value() -> None:
    reply_with([change(theme="barcode", action="leave_empty", new_value="TBD", source_quote="leave that empty")])
    _, (c,) = parse_email(SAMPLE_EMAIL)
    assert c.new_value is None


def test_junk_theme_is_inferred() -> None:
    reply_with([change(theme="packaging", target_description="Barcode", action="leave_empty",
                       source_quote="leave that empty for now")])
    _, (c,) = parse_email(SAMPLE_EMAIL)
    assert c.theme == "barcode"


def test_changes_are_numbered_in_email_order() -> None:
    reply_with(list(reversed(SAMPLE_REPLY)))
    _, changes = parse_email(SAMPLE_EMAIL)
    assert [c.id for c in changes] == ["C1", "C2", "C3", "C4", "C5"]
    assert changes[0].theme == "weight" and changes[-1].theme == "barcode"


def test_ground_returns_none_when_absent() -> None:
    assert ground("not in there", SAMPLE_EMAIL) is None
    assert ground("", SAMPLE_EMAIL) is None


# ---------------------------------------------------------------- live (opt-in)
@pytest.mark.skipif(not os.getenv("BRIEFFORGE_LIVE"), reason="set BRIEFFORGE_LIVE=1 to call the real model")
def test_live_sample_matches_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "LLM_CACHE_DIR", config.DATA_DIR / "llm_cache")   # real cache: fills it for offline demo
    _, changes = parse_email(SAMPLE_EMAIL)
    expected = json.loads(FIXTURE.read_text())["changes"]
    assert [(c.theme, c.action) for c in changes] == [(e["theme"], e["action"]) for e in expected]
    assert [c.source_sentence_ids for c in changes] == [e["source_sentence_ids"] for e in expected]
    assert all(c.source_quote in SAMPLE_EMAIL for c in changes)
