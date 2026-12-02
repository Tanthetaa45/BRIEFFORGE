"""
WHAT THIS FILE IS FOR
  Turns the product team's informal email into numbered sentences (S1..Sn) and a list of ATOMIC
  changes (C1..Cn): one item per element changed ("oil and honey" = two items).
  The LLM reads the English; code then enforces the trust rules on what it returned:
    * every source_quote is an exact substring of the email (recovered from a near-miss if the
      model changed quotes/case/spacing, otherwise replaced by the sentence and down-weighted);
    * old/new values are copied with the email's exact characters when they appear in it;
    * every number in a value must appear in the email, else certainty drops (no invented numbers);
    * sentence ids are recomputed from where the quote really sits, not trusted from the model;
    * "remove line X" + "replace X with Y" for the same text merge into one replace;
    * duplicates are dropped and changes are numbered C1.. in email order.
  Must yield C1-C5 for the sample (tests/fixtures/sample_state.json).

WHERE IT SITS IN THE WORKFLOW
  graph node `parse_email` -> parse_email(email_text)
      -> split_sentences()  (pure code)
      -> gateway.complete_json(prompts.EMAIL_PARSER, REASONING_MODEL)
      -> _post_check()      (pure code)
      -> state.sentences, state.changes
      -> locator.py (where on the pack) -> ripple.py (what else follows) -> conflicts.py
  Raises gateway.LLMUnavailable if no model can answer and nothing is cached; the graph then
  falls back to the fixture / shows "AI service busy".

ON THE FRONTEND
  Step 1 "Upload": the email box shows sentence numbers S1..S5 from split_sentences().
  Step 2 "Check" -> "Changes found" tab: one card per EmailChange ("Net weight: 480 g -> 600 g"),
  with the quoted sentence it came from (S1), grouped by theme (weight / recipe / copy / barcode).
  A change whose certainty dropped shows an amber "check this" chip.

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import logging
import re
from typing import Literal, cast, get_args

from pydantic import BaseModel, Field

from .. import config
from ..llm import gateway
from ..llm.prompts import EMAIL_PARSER
from ..models import EmailChange, Sentence

log = logging.getLogger("briefforge.email_parser")

Theme = Literal["weight", "recipe", "copy", "barcode", "other"]
Action = Literal["replace", "remove", "add", "leave_empty"]
THEMES: tuple[str, ...] = get_args(Theme)
ACTIONS: tuple[str, ...] = get_args(Action)

# Words the model sometimes uses instead of our four actions.
_ACTION_ALIASES: dict[str, str] = {
    "change": "replace", "update": "replace", "swap": "replace", "modify": "replace",
    "delete": "remove", "drop": "remove",
    "insert": "add", "new": "add",
    "leave empty": "leave_empty", "leave-empty": "leave_empty", "leave_blank": "leave_empty", "blank": "leave_empty",
}
# Fallback theme guess when the model returns something outside our five themes.
_THEME_HINTS: list[tuple[str, str]] = [
    ("barcode", r"barcode|upc|ean|gtin|gs1"),
    ("weight", r"\bweight\b|\bnet\b|\b\d+\s*(?:g|kg|oz|lb)\b|pack size"),
    ("recipe", r"ingredient|recipe|oil|honey|syrup|sugar|salt|flour|nut"),
    ("copy", r"tagline|copy|line|claim|slogan|text|headline"),
]
# Abbreviations whose full stop does not end a sentence.
_ABBREVIATIONS = {"e.g", "i.e", "etc", "approx", "vs", "mr", "mrs", "ms", "dr", "no", "fig"}

# Quote characters: straight quotes toggle; curly quotes open/close explicitly.
_OPEN_QUOTES = {"“": "”", "‘": "’"}
_STRAIGHT_QUOTE = '"'


# ---------------------------------------------------------------- sentences
def split_sentences(email_text: str) -> list[Sentence]:
    """Split into S1..Sn with exact character offsets (email[start:end] == text).

    Boundaries: '.', '!' or '?' followed by whitespace/end, a ':' followed by whitespace (the spec
    numbers "We are also simplifying the recipe:" as its own sentence), and blank lines. Nothing
    inside quotation marks is ever a boundary, so a quoted tagline ending in '!' stays whole.
    """
    bounds: list[tuple[int, int]] = []
    start = 0
    closing: list[str] = []          # stack of expected closing curly quotes
    in_straight = False              # inside "..." with straight quotes
    n = len(email_text)
    i = 0
    while i < n:
        ch = email_text[i]
        if ch == _STRAIGHT_QUOTE:
            in_straight = not in_straight
        elif ch in _OPEN_QUOTES:
            closing.append(_OPEN_QUOTES[ch])
        elif closing and ch == closing[-1]:
            closing.pop()
        quoted = in_straight or bool(closing)
        nxt = email_text[i + 1] if i + 1 < n else ""
        end_here = False
        if not quoted:
            if ch in ".!?" and (nxt == "" or nxt.isspace()):
                word = re.findall(r"[\w.]+$", email_text[start:i])
                end_here = not (ch == "." and word and word[0].lower().rstrip(".") in _ABBREVIATIONS)
            elif ch == ":" and nxt.isspace():
                end_here = True
            elif ch == "\n" and nxt == "\n":
                end_here = True
        if end_here:
            bounds.append((start, i + 1))
            start = i + 1
        i += 1
    if start < n:
        bounds.append((start, n))

    sentences: list[Sentence] = []
    for a, b in bounds:
        chunk = email_text[a:b]
        lead = len(chunk) - len(chunk.lstrip())            # trim whitespace but keep exact offsets
        text = chunk.strip()
        if not text:
            continue
        s0 = a + lead
        sentences.append(Sentence(id=f"S{len(sentences) + 1}", text=text, start=s0, end=s0 + len(text)))
    return sentences


def numbered(sentences: list[Sentence]) -> str:
    """'S1: ...' lines, the form the LLM (and the Upload screen) sees."""
    return "\n".join(f"{s.id}: {s.text}" for s in sentences)


# ---------------------------------------------------------------- grounding helpers
_FOLD = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                       " ": " "})


def _fold_with_map(text: str) -> tuple[str, list[int]]:
    """Lowercase, unify quotes/dashes and collapse whitespace, remembering where each folded
    character came from in the original, so a match can be mapped back to exact original text."""
    out: list[str] = []
    idx: list[int] = []
    prev_space = False
    for i, ch in enumerate(text.translate(_FOLD).lower()):
        if ch.isspace():
            if prev_space or not out:
                continue
            out.append(" ")
            idx.append(i)
            prev_space = True
        else:
            out.append(ch)
            idx.append(i)
            prev_space = False
    return "".join(out), idx


def ground(fragment: str | None, email_text: str) -> tuple[int, int] | None:
    """Where `fragment` sits in the email: exact match first, then a case/quote/space-insensitive
    match. Returns (start, end) in the ORIGINAL email, or None if it is not there at all."""
    if not fragment or not fragment.strip():
        return None
    frag = fragment.strip()
    pos = email_text.find(frag)
    if pos >= 0:
        return pos, pos + len(frag)
    folded_email, idx = _fold_with_map(email_text)
    folded_frag, _ = _fold_with_map(frag)
    # Models often drop or add the surrounding quote marks; try with them stripped too.
    for candidate in (folded_frag, folded_frag.strip("\"' ")):
        if not candidate:
            continue
        p = folded_email.find(candidate)
        if p >= 0:
            return idx[p], idx[p + len(candidate) - 1] + 1
    return None


def _numbers(text: str | None) -> set[str]:
    """Numeric tokens in a value: '600 g' -> {'600'}, '1.5kg' -> {'1.5'}."""
    return set(re.findall(r"\d+(?:[.,]\d+)?", text or ""))


def _exact_copy(value: str | None, email_text: str) -> str | None:
    """If the value is in the email (allowing quote/case/space differences), return the email's
    exact characters for it, minus wrapping quote marks; otherwise return the value unchanged."""
    if value is None:
        return None
    span = ground(value, email_text)
    if span is None:
        return value.strip()
    return email_text[span[0]:span[1]].strip().strip("\"“”")


def _norm_key(value: str | None) -> str:
    folded, _ = _fold_with_map(value or "")
    return re.sub(r"[^a-z0-9]+", " ", folded).strip()


# ---------------------------------------------------------------- LLM output schema (lenient on purpose)
class _RawChange(BaseModel):
    """What we accept from the model. Strings rather than Literals, so one odd value does not throw
    away the whole reply; _post_check() normalises or drops each item instead."""
    theme: str = "other"
    action: str = "replace"
    target_description: str = ""
    old_value: str | None = None
    new_value: str | None = None
    source_sentence_ids: list[str] = Field(default_factory=list)
    source_quote: str = ""


class _RawReply(BaseModel):
    changes: list[_RawChange] = Field(default_factory=list)


# ---------------------------------------------------------------- post-checks
def _norm_action(raw: str) -> str | None:
    a = raw.strip().lower().replace(" ", "_")
    a = _ACTION_ALIASES.get(raw.strip().lower(), a)
    return a if a in ACTIONS else None


def _norm_theme(raw: str, *texts: str | None) -> str:
    t = raw.strip().lower()
    if t in THEMES:
        return t
    blob = " ".join(x for x in texts if x).lower()
    for theme, pattern in _THEME_HINTS:
        if re.search(pattern, blob):
            return theme
    return "other"


def _sentences_for(span: tuple[int, int], sentences: list[Sentence]) -> list[str]:
    """Ids of the sentences a character span overlaps."""
    return [s.id for s in sentences if s.start < span[1] and span[0] < s.end]


def _post_check(raw: list[_RawChange], email_text: str, sentences: list[Sentence]) -> list[EmailChange]:
    by_id = {s.id: s for s in sentences}
    staged: list[tuple[int, EmailChange]] = []      # (position in email, change) for ordering

    for item in raw:
        action = _norm_action(item.action)
        if action is None:
            log.warning("dropping change with unknown action %r", item.action)
            continue
        certainty = 1.0

        # 1. Ground the quote in the email (closed-world: it must be the email's own words).
        span = ground(item.source_quote, email_text)
        if span is None:
            span = ground(item.new_value, email_text) or ground(item.old_value, email_text)
            if span is None:
                sid = next((x for x in item.source_sentence_ids if x in by_id), None)
                if sid is None:
                    log.warning("dropping change with no grounding in the email: %r", item.source_quote)
                    continue
                span = (by_id[sid].start, by_id[sid].end)
            certainty = min(certainty, 0.6)          # the model's quote was not verbatim
        quote = email_text[span[0]:span[1]]

        # 2. Copy values with the email's exact characters (straight vs curly quotes, '&').
        old_value = _exact_copy(item.old_value, email_text)
        new_value = None if action in ("remove", "leave_empty") else _exact_copy(item.new_value, email_text)

        # 3. No invented numbers: every number in a value must appear in the email.
        email_numbers = _numbers(email_text)
        if not (_numbers(old_value) | _numbers(new_value)) <= email_numbers:
            log.warning("number not in email for %r -> %r", old_value, new_value)
            certainty = min(certainty, 0.5)

        # 4. Sentence ids from the quote's real position, not from the model.
        sids = _sentences_for(span, sentences) or [x for x in item.source_sentence_ids if x in by_id]

        staged.append((span[0], EmailChange(
            id="", theme=cast(Theme, _norm_theme(item.theme, item.target_description, old_value, new_value)),
            action=cast(Action, action),
            target_description=item.target_description.strip() or (old_value or new_value or "Unnamed change"),
            old_value=old_value, new_value=new_value, source_sentence_ids=sids,
            source_quote=quote, certainty=certainty)))

    changes = _merge_remove_replace([c for _, c in sorted(staged, key=lambda t: t[0])])
    changes = _dedupe(changes)
    for i, c in enumerate(changes, 1):
        c.id = f"C{i}"
    return changes


def _merge_remove_replace(changes: list[EmailChange]) -> list[EmailChange]:
    """'Remove line X' + 'replace X with Y' are one instruction (spec: instruction_overlap)."""
    replaces = [c for c in changes if c.action == "replace" and c.old_value]
    out: list[EmailChange] = []
    for c in changes:
        twin = next((r for r in replaces if c.action == "remove" and c.old_value
                     and _norm_key(r.old_value) == _norm_key(c.old_value)), None)
        if twin is not None:
            twin.source_sentence_ids = sorted(set(twin.source_sentence_ids) | set(c.source_sentence_ids),
                                              key=lambda s: int(s[1:]))
            continue
        out.append(c)
    return out


def _dedupe(changes: list[EmailChange]) -> list[EmailChange]:
    seen: set[tuple[str, str, str, str]] = set()
    out: list[EmailChange] = []
    for c in changes:
        key = (c.action, c.theme, _norm_key(c.old_value), _norm_key(c.new_value or c.target_description))
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


# ---------------------------------------------------------------- public API
def parse_email(email_text: str) -> tuple[list[Sentence], list[EmailChange]]:
    """Email -> (sentences S1..Sn, atomic changes C1..Cn). One LLM call; everything else is code."""
    sentences = split_sentences(email_text)
    user = (f"EMAIL (verbatim):\n<<<\n{email_text}\n>>>\n\n"
            f"NUMBERED SENTENCES:\n{numbered(sentences)}")
    reply = gateway.complete_json(EMAIL_PARSER, user, model=config.REASONING_MODEL, schema=_RawReply)
    return sentences, _post_check(reply.changes, email_text, sentences)
