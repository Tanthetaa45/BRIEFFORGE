"""
WHAT THIS FILE IS FOR
  Finds WHERE on the artwork each requested change lands, returning every occurrence.
  Ladder: exact match on normalised text -> RapidFuzz fuzzy match (>= FUZZY_THRESHOLD) -> LLM
  adjudication only when several candidates remain, and the LLM may only return IDs from the
  candidate list (closed-world rule). For inline edits (oil / honey inside the ingredient block)
  it returns the exact phrase as matched_text. Figures match with either decimal mark ('4.5%' finds a printed
  '4,5%') but never by squashing punctuation ('4.5%' never matches '45%'). Nothing found -> Locator(not_found=True), which
  becomes a visible conflict, never a silent skip.

WHERE IT SITS IN THE WORKFLOW
  graph node `locate`: changes (email_parser) + elements (extract) -> locate() -> state.locators
      -> ripple.py, conflicts.py, assemble.py (element_ids + current values for each row)

ON THE FRONTEND
  The coloured highlight boxes on the artwork that light up as soon as changes are found, and the
  "how it was matched: exact / fuzzy" evidence chip on each row.

Owner: Shivang. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import logging
import re

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from .. import config
from ..knowledge import units
from ..llm import gateway, prompts
from ..models import ArtworkElement, EmailChange, Locator
from .extract import normalize, squash

log = logging.getLogger("briefforge.locator")

# Verbatim fallback from spec §4.5 in case prompts.CANDIDATE_ADJUDICATOR is still a stub.
_ADJUDICATOR_SYSTEM = (
    "You are given one requested packaging change and a list of candidate text elements from "
    "the artwork, each with id, panel and text. Return JSON: "
    '{"affected_ids": [...], "reasons": {id: reason}, "uncertain": bool}. '
    "Use ONLY ids from the list. Include EVERY candidate the change applies to, not just the best. "
    "If you cannot tell, set uncertain=true and include all plausible ids."
)

_STOPWORDS = {
    "in", "on", "of", "the", "a", "an", "and", "or", "to", "from", "with", "only",
    "for", "now", "new", "old", "pack", "packaging", "artwork", "list", "statement",
    "copy", "line", "text", "ingredient", "ingredients", "replace", "remove", "change",
}


class _AdjudicationResult(BaseModel):
    affected_ids: list[str] = Field(default_factory=list)
    reasons: dict[str, str] = Field(default_factory=dict)
    uncertain: bool = False


def _split_top_level_segments(text: str) -> list[str]:
    """Split an ingredient/list block on commas outside parentheses."""
    body = re.sub(r"^(?:ingredients?|allergens?|contains)\s*:\s*", "", text, flags=re.I)
    segments: list[str] = []
    depth = 0
    start = 0
    for idx, ch in enumerate(body):
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif ch in {",", ";"} and depth == 0 and not (
                ch == "," and 0 < idx < len(body) - 1 and body[idx - 1].isdigit() and body[idx + 1].isdigit()):
            # (a decimal comma, as in "cacao 4,5%", never splits the list)
            seg = body[start:idx].strip(" .")
            if seg:
                segments.append(seg)
            start = idx + 1
    tail = body[start:].strip(" .")
    if tail:
        segments.append(tail)
    return segments


def _word_boundary_match(needle_norm: str, haystack_norm: str) -> bool:
    """True if needle_norm appears in haystack_norm respecting word boundaries on alphanumeric edges."""
    if not needle_norm:
        return False
    prefix = r"\b" if needle_norm[0].isalnum() else ""
    suffix = r"\b" if needle_norm[-1].isalnum() else ""
    return re.search(prefix + re.escape(needle_norm) + suffix, haystack_norm) is not None


def _extract_exact_phrase(el: ArtworkElement, needle: str, is_weight: bool = False) -> str:
    """Return the exact substring on the artwork that corresponds to `needle` inside `el.text`."""
    if not needle:
        return el.text
    # Use the decimal mark the artwork prints ("4.5%" in the email, "4,5%" on a French pack).
    hay = el.search_text or normalize(el.text)
    needle = next((v for v in units.decimal_variants(needle) if _word_boundary_match(normalize(v), hay)), needle)

    # Weight match: return the raw weight token printed on the pack (e.g. "480g").
    if is_weight:
        needle_ws = units.parse_weights(needle)
        el_ws = units.parse_weights(el.text)
        if needle_ws and el_ws:
            target_g = needle_ws[0].grams
            for w in el_ws:
                if abs(w.grams - target_g) <= 0.5:
                    return w.raw
        if el_ws:
            return el_ws[0].raw

    needle_norm = normalize(needle)
    # If the whole element essentially IS the target (tagline, short badge, weight), keep full element text.
    if needle_norm == el.search_text or len(el.search_text) <= len(needle_norm) + 8:
        return el.text

    # Long block (e.g. ingredient list): locate the exact top-level comma segment.
    segments = _split_top_level_segments(el.text)
    if len(segments) > 1:
        matched_segs = [s for s in segments if _word_boundary_match(needle_norm, normalize(s))]
        if matched_segs:
            joined = ", ".join(matched_segs)
            # The comma split failed when the segment has unbalanced brackets (an OCR'd "(" that never
            # closes swallows the rest of the list) or is far longer than the needle. Narrow to the needle
            # itself plus its declared percentage ("Honey (1%)") instead of returning half the list.
            if joined.count("(") != joined.count(")") or len(joined) > len(needle) + 40:
                m = re.search(r"\b" + re.escape(needle.strip()) + r"\b(?:\s*\(\s*\d+(?:\.\d+)?\s*%\s*\))?",
                              el.text, re.I)
                if m:
                    return m.group(0)
            return joined

    # Otherwise try a quote/whitespace-tolerant regex span directly inside el.text.
    tokens = [re.escape(t) for t in needle_norm.split() if t]
    if tokens:
        sep = r"[\s\u00a0]+"
        pattern = sep.join(tokens).replace(r"and", r"(?:and|&|＆)")
        m = re.search(pattern, el.text, re.I)
        if m:
            return m.group(0)

    return el.text


def _keywords_from_change(change: EmailChange) -> list[str]:
    """Extract search keywords when old_value is omitted (e.g. 'Oil in ingredient list')."""
    raw_parts = [change.target_description or ""]
    if change.new_value:
        raw_parts.append(change.new_value)
    words = re.findall(r"[a-zA-Z0-9]+", " ".join(raw_parts).lower())
    seen: set[str] = set()
    out: list[str] = []
    # Prefer target_description words first, then new_value words.
    for w in words:
        if len(w) >= 3 and w not in _STOPWORDS and w not in seen:
            seen.add(w)
            out.append(w)
    return out


def _adjudicate(change: EmailChange, candidates: list[ArtworkElement]) -> tuple[list[str], bool]:
    """Ask the fast LLM to pick affected IDs strictly from `candidates` (closed-world rule)."""
    allowed = {e.id for e in candidates}
    sys_prompt = prompts.CANDIDATE_ADJUDICATOR or _ADJUDICATOR_SYSTEM
    payload = {
        "change": {
            "id": change.id,
            "theme": change.theme,
            "action": change.action,
            "target_description": change.target_description,
            "old_value": change.old_value,
            "new_value": change.new_value,
            "source_quote": change.source_quote,
        },
        "candidates": [
            {"id": e.id, "panel": e.panel, "text": e.text}
            for e in candidates
        ],
    }
    import json
    try:
        res: _AdjudicationResult = gateway.complete_json(
            sys_prompt,
            json.dumps(payload, ensure_ascii=False),
            model=config.FAST_MODEL,
            schema=_AdjudicationResult,
            temperature=0.0,
        )
    except (gateway.LLMUnavailable, gateway.LLMBadOutput) as exc:
        log.warning("LLM adjudication skipped for %s (%s); keeping deterministic candidates", change.id, exc)
        return [e.id for e in candidates], True

    filtered: list[str] = []
    for eid in res.affected_ids:
        if eid in allowed:
            if eid not in filtered:
                filtered.append(eid)
        else:
            log.warning("Closed-world violation: adjudicator returned unknown ID %s for %s; discarded", eid, change.id)

    if not filtered:
        return [e.id for e in candidates], True
    return filtered, res.uncertain


def _match_weight_change(change: EmailChange, text_elements: list[ArtworkElement]) -> Locator | None:
    """Match a weight change across all occurrences, supporting '480 g' vs '480g' and weight fallback."""
    needle = change.old_value or ""
    needle_ws = units.parse_weights(needle)
    if not needle_ws:
        return None
    target_g = needle_ws[0].grams
    hits: list[tuple[ArtworkElement, str]] = []
    for el in text_elements:
        for w in units.parse_weights(el.text):
            if abs(w.grams - target_g) <= 0.5:
                hits.append((el, w.raw))
                break
    if not hits:
        return None
    eids = [el.id for el, _ in hits]
    matched = {el.id: raw for el, raw in hits}
    return Locator(
        change_id=change.id,
        element_ids=eids,
        matched_text=matched,
        match_method="exact",
        confidence=0.97,
        not_found=False,
        multiple_occurrences=len(eids) > 1,
    )


# Elements naming a nutrient or a per-quantity basis hold nutrition figures, never the net weight.
_NUTRITION_WORDS = re.compile(
    r"\b(fat|saturates?|sugars?|salt|sodium|protein|carbohydrates?|fib(?:re|er)|energy|calories|kcal|kj"
    r"|cholesterol|serving|per\s*100|typical\s+values|daily\s+value)\b")


def _match_weight_statement_fallback(change: EmailChange, text_elements: list[ArtworkElement]) -> Locator | None:
    """The email's old weight is not printed anywhere (e.g. email says "from 454 g", pack says "480g"), or
    the email gives no old weight at all ("the pack goes down to 400 g"). Point at the pack's actual
    net-weight statement instead of reporting not_found, so reconcile can raise a `value_mismatch`
    ("email says 454 g, artwork shows 480g") — spec acceptance test M6 — and the weight rules anchor to it.
    Only weights within 0.5x-2x of the email's value (old, else new) count, so nutrition figures such as
    "per 100g" or "15g" are never mistaken for the net weight. Low confidence: the user confirms it."""
    needle_ws = units.parse_weights(change.old_value or "") or units.parse_weights(change.new_value or "")
    if not needle_ws:
        return None
    target_g = needle_ws[0].grams
    hits: list[tuple[ArtworkElement, str]] = []
    for el in text_elements:
        if _NUTRITION_WORDS.search(el.search_text):
            continue                                   # "Fat 3.8g", "per 100g", "Sugars 2.4g" are not net weights
        for w in units.parse_weights(el.text):
            if 0.5 * target_g <= w.grams <= 2 * target_g:
                hits.append((el, w.raw))
                break
    if not hits:
        return None
    eids = [el.id for el, _ in hits]
    return Locator(
        change_id=change.id,
        element_ids=eids,
        matched_text={el.id: raw for el, raw in hits},
        match_method="fuzzy",
        confidence=0.6,
        not_found=False,
        multiple_occurrences=len(eids) > 1,
    )


def _locate_exact(needle: str, text_elements: list[ArtworkElement], is_weight: bool) -> list[tuple[ArtworkElement, str]]:
    """Rung 1: exact normalized / squashed search over all non-dieline text elements."""
    variants = [normalize(v) for v in units.decimal_variants(needle)]
    needle_sq = squash(needle)
    # Squashing drops punctuation, so "4.5%" would also "match" a printed "45%": figures are matched
    # only with their decimal mark (either one), never squashed.
    squash_ok = len(needle_sq) >= 3 and not re.search(r"\d", needle)
    hits: list[tuple[ArtworkElement, str]] = []
    for el in text_elements:
        el_norm = el.search_text or normalize(el.text)
        matched = False
        if any(_word_boundary_match(v, el_norm) for v in variants):
            matched = True
        elif squash_ok and needle_sq in squash(el.text):
            matched = True
        if matched:
            hits.append((el, _extract_exact_phrase(el, needle, is_weight=is_weight)))
    return hits


def _locate_fuzzy_with_old(
    needle: str, text_elements: list[ArtworkElement], is_weight: bool
) -> list[tuple[ArtworkElement, str, float]]:
    """Rung 2: RapidFuzz partial_ratio >= FUZZY_THRESHOLD over elements and comma-separated segments."""
    needle_norm = normalize(needle)
    scored: list[tuple[ArtworkElement, str, float]] = []
    for el in text_elements:
        el_norm = el.search_text or normalize(el.text)
        # Check whole element AND individual comma segments for long blocks.
        best_score = float(fuzz.partial_ratio(needle_norm, el_norm))
        best_phrase = el.text
        segments = _split_top_level_segments(el.text)
        if len(segments) > 1:
            for seg in segments:
                s_norm = normalize(seg)
                sc = float(fuzz.partial_ratio(needle_norm, s_norm))
                # Penalize matching a tiny segment against a much longer needle.
                if len(s_norm) < 0.5 * len(needle_norm):
                    sc = min(sc, float(fuzz.ratio(needle_norm, s_norm)))
                if sc >= best_score:
                    best_score = sc
                    best_phrase = seg
        else:
            # For short elements, ensure overall similarity isn't inflated by a small substring.
            if len(el_norm) < 0.5 * len(needle_norm):
                best_score = float(fuzz.ratio(needle_norm, el_norm))
            elif best_score >= config.FUZZY_THRESHOLD:
                best_phrase = _extract_exact_phrase(el, needle, is_weight=is_weight)

        if best_score >= config.FUZZY_THRESHOLD:
            scored.append((el, best_phrase, best_score))

    scored.sort(key=lambda x: x[2], reverse=True)
    return scored


def _locate_without_old(change: EmailChange, text_elements: list[ArtworkElement]) -> list[tuple[ArtworkElement, str, float]]:
    """When old_value is None (e.g. 'the oil is now sunflower oil only'), search target keywords across segments."""
    keywords = _keywords_from_change(change)
    if not keywords:
        return []
    # Use the primary target keyword(s) from target_description first.
    target_words = [
        w for w in re.findall(r"[a-zA-Z0-9]+", (change.target_description or "").lower())
        if len(w) >= 3 and w not in _STOPWORDS
    ] or keywords[:1]

    hits: list[tuple[ArtworkElement, str, float]] = []
    for el in text_elements:
        segments = _split_top_level_segments(el.text)
        matched_segs: list[str] = []
        best_score = 0.0
        for seg in segments:
            s_norm = normalize(seg)
            for kw in target_words:
                if _word_boundary_match(kw, s_norm):
                    matched_segs.append(seg)
                    best_score = max(best_score, 90.0)
                    break
        if matched_segs:
            hits.append((el, ", ".join(matched_segs), best_score))

    # Fuzzy matching only as a last resort, when no element contains the subject as a whole word:
    # otherwise "certification" would fuzzily drag in "CERTIFIED VEGAN" next to the real "organic" hits.
    if not hits:
        for el in text_elements:
            el_norm = el.search_text or normalize(el.text)
            for kw in target_words:
                sc = float(fuzz.partial_ratio(kw, el_norm))
                if sc >= config.FUZZY_THRESHOLD and len(el_norm) >= len(kw):
                    hits.append((el, el.text, sc))
                    break

    hits.sort(key=lambda x: x[2], reverse=True)
    return hits


def _locate_one(change: EmailChange, elements: list[ArtworkElement]) -> Locator:
    """Run the locator ladder for a single EmailChange."""
    # Adding new copy: there is nothing on the pack to find, and that is not a "not found" problem.
    # assemble.py places it on the panel the email names ("on the front").
    if change.action == "add":
        return Locator(change_id=change.id, element_ids=[], matched_text={}, match_method="none",
                       confidence=0.9, not_found=False, multiple_occurrences=False)
    # Non-text: barcode / UPC geometry elements.
    desc_low = (change.target_description or "").lower()
    if change.theme == "barcode" or "barcode" in desc_low or "upc" in desc_low:
        bars = [e for e in elements if e.kind == "barcode"]
        if not bars:
            bars = [e for e in elements if e.kind == "text" and any(k in e.search_text for k in ("barcode", "upc", "ean", "gtin"))]
        if bars:
            return Locator(
                change_id=change.id,
                element_ids=[b.id for b in bars],
                matched_text={b.id: b.text for b in bars},
                match_method="geometry",
                confidence=0.9,
                not_found=False,
                multiple_occurrences=len(bars) > 1,
            )
        return Locator(change_id=change.id, not_found=True)

    # Text copy AND vision graphics (logos, certification marks): a brand rename must reach the logo,
    # losing a certification must reach the mark.
    text_elements = [e for e in elements if e.kind in ("text", "graphic")]
    is_weight = change.theme == "weight"

    # Rung 1a: Exact weight value match if weight change.
    if is_weight and change.old_value:
        wloc = _match_weight_change(change, text_elements)
        if wloc is not None:
            return wloc

    # Rung 1b: Exact normalized / squashed text match when old_value is given.
    if change.old_value:
        exact_hits = _locate_exact(change.old_value, text_elements, is_weight=is_weight)
        if exact_hits:
            eids = [el.id for el, _ in exact_hits]
            matched = {el.id: phrase for el, phrase in exact_hits}
            conf = 0.98 if len(change.old_value) > 20 else 0.97
            return Locator(
                change_id=change.id,
                element_ids=eids,
                matched_text=matched,
                match_method="exact",
                confidence=conf,
                not_found=False,
                multiple_occurrences=len(eids) > 1,
            )

        # Rung 2: RapidFuzz fuzzy match.
        fuzzy_hits = _locate_fuzzy_with_old(change.old_value, text_elements, is_weight=is_weight)
        if fuzzy_hits:
            candidates = [el for el, _, _ in fuzzy_hits]
            phrase_by_id = {el.id: phrase for el, phrase, _ in fuzzy_hits}
            score_by_id = {el.id: sc for el, _, sc in fuzzy_hits}
            if len(candidates) > 1:
                chosen_ids, uncertain = _adjudicate(change, candidates)
                conf = min(0.85, max(score_by_id[i] / 100.0 for i in chosen_ids))
                if uncertain:
                    conf = min(conf, 0.75)
                return Locator(
                    change_id=change.id,
                    element_ids=chosen_ids,
                    matched_text={i: phrase_by_id[i] for i in chosen_ids},
                    match_method="adjudicated",
                    confidence=round(conf, 2),
                    not_found=False,
                    multiple_occurrences=len(chosen_ids) > 1,
                )
            el, phrase, sc = fuzzy_hits[0]
            return Locator(
                change_id=change.id,
                element_ids=[el.id],
                matched_text={el.id: phrase},
                match_method="fuzzy",
                confidence=round(min(0.92, sc / 100.0), 2),
                not_found=False,
                multiple_occurrences=False,
            )

    # Rung 3 (weight only): the stated old weight is not on the pack, or no old weight was given ->
    # use the pack's net-weight statement (value_mismatch instead of not_found; weight rules anchor to it).
    if is_weight:
        wfallback = _match_weight_statement_fallback(change, text_elements)
        if wfallback is not None:
            return wfallback

    # Rung 2b / 4: old_value is None (e.g. "oil is now sunflower oil only") OR the stated value is not printed
    # because the email names a concept ("losing our organic certification") -> search the change's subject
    # words (target_description) + fuzzy, then the adjudicator picks among those real candidates only.
    if not change.old_value or not is_weight:
        kw_hits = _locate_without_old(change, text_elements)
        if kw_hits:
            candidates = [el for el, _, _ in kw_hits]
            phrase_by_id = {el.id: phrase for el, phrase, _ in kw_hits}
            if len(candidates) > 1:
                chosen_ids, uncertain = _adjudicate(change, candidates)
                return Locator(
                    change_id=change.id,
                    element_ids=chosen_ids,
                    matched_text={i: phrase_by_id[i] for i in chosen_ids},
                    match_method="adjudicated",
                    confidence=0.75 if uncertain else 0.88,
                    not_found=False,
                    multiple_occurrences=len(chosen_ids) > 1,
                )
            el, phrase, sc = kw_hits[0]
            return Locator(
                change_id=change.id,
                element_ids=[el.id],
                matched_text={el.id: phrase},
                match_method="fuzzy",
                confidence=round(min(0.9, sc / 100.0), 2),
                not_found=False,
                multiple_occurrences=False,
            )

    # Nothing found -> visible Conflict, never a silent skip.
    return Locator(
        change_id=change.id,
        element_ids=[],
        matched_text={},
        match_method="none",
        confidence=0.0,
        not_found=True,
        multiple_occurrences=False,
    )


def locate(changes: list[EmailChange], elements: list[ArtworkElement]) -> list[Locator]:
    """Locate every requested change on the artwork, returning one Locator per EmailChange."""
    return [_locate_one(change, elements) for change in changes]
