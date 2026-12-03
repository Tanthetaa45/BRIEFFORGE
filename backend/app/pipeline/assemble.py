"""
WHAT THIS FILE IS FOR
  Builds the final brief the designer receives:
    * BriefRows with the six required columns (Element | Current value | New value | Location |
      Reason | Source): one row per requested change (listing every occurrence), one per implied
      change, with the user's answers applied (e.g. "Remove the claim" -> REMOVE, "Trust content
      sheet (9%)" -> Date Syrup (9%), "Skip this change" -> no row). Rows whose answer was the
      default carry a `default_applied` flag. Ordered by theme (weight, recipe, copy, barcode,
      other), requested before implied, informational last; numbered R1..Rn.
    * the grouped Do-Not-Change list: every element no row touches, in exactly one group —
      dieline marks, barcode quiet zone (always, even when the barcode row says LEAVE EMPTY),
      "adjacent to a change — do not move" neighbours, brand identity, product identity,
      nutrition, claims, other copy.
  Nothing here invents artwork values: current values come from locators / implied changes, which
  come from the extractor; verify.py re-checks every row afterwards.

WHERE IT SITS IN THE WORKFLOW
  graph node `assemble`: changes (email_parser) + locators (locator) + implied (ripple) +
      conflicts (conflicts.py) + answers (user) + elements (extract)
      -> assemble() -> state.rows, state.do_not_change -> verify.py -> review interrupt
  Re-run when the user changes an answer during review (graph keeps earlier row decisions).

ON THE FRONTEND
  Step 3 "Review": every row of the six-column table with its origin badge (Requested / Implied /
  AI-suggested / From your answer), confidence and flags, and the "Do not change" drawer.

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable

from ..knowledge import units
from ..models import (ArtworkElement, BriefRow, Conflict, DoNotChange, EmailChange, ImpliedChange, Locator,
                      RowOrigin)
from .extract import panel_label
from .ripple import ADD_SUFFIX, find_phrase

THEME_ORDER = ["weight", "recipe", "copy", "barcode", "other"]
NONE_ON_PACK = "(none on pack)"
NOT_FOUND = "(not found on artwork)"
OUTSIDE_ARTWORK = "Whole carton (outside artwork scope)"
LEAVE_EMPTY_BARCODE = "LEAVE EMPTY — keep space and quiet zone, no placeholder"
# Implied rules belong to the theme of the change that triggered them; AI suggestions follow their trigger too.
_RULE_THEME = {"R-WEIGHT": "weight", "R-ING": "recipe", "R-COPY": "copy", "R-BAR": "barcode"}


# ---------------------------------------------------------------- small helpers
def _location(element_ids: list[str], by_id: dict[str, ArtworkElement]) -> str:
    """'Back panel, page 1' / 'Back panel + Left panel, page 1' — what the designer reads."""
    els = [by_id[i] for i in element_ids if i in by_id]
    if not els:
        return OUTSIDE_ARTWORK
    panels = list(dict.fromkeys(panel_label(e.panel) for e in els))
    pages = sorted({e.page for e in els})
    return f"{' + '.join(panels)}, page{'s' if len(pages) > 1 else ''} {', '.join(map(str, pages))}"


def _title_like(sample: str, value: str) -> str:
    """Mirror the artwork's capitalisation: 'Honey (1%)' style -> 'Date Syrup'."""
    if sample.isupper():
        return value.upper()
    if sample[:1].isupper():
        return " ".join(w[:1].upper() + w[1:] for w in value.split())
    return value


def _short_quote(change: EmailChange, limit: int = 90) -> str:
    q = " ".join(change.source_quote.split())
    return q if len(q) <= limit else q[: limit - 1] + "…"


def _email_source(change: EmailChange) -> str:
    sids = ", ".join(change.source_sentence_ids) or "email"
    return f"Email {sids}: “{_short_quote(change)}”"


def _answered(qid: str | None, answers: dict[str, str]) -> str | None:
    return answers.get(qid) if qid else None


# ---------------------------------------------------------------- requested rows
def _element_name(change: EmailChange, located_in_ingredients: bool) -> str:
    target = change.target_description.strip()
    if change.theme == "weight":
        return "Net weight statement"
    if change.theme == "barcode":
        return "Barcode graphic and digits"
    if change.theme == "recipe" or located_in_ingredients:
        # Name the row after the ingredient itself: old value ("honey"), else the target minus
        # trailing context ("Oil in ingredient list" / "honey in Berry Crunch" -> "oil" / "honey").
        old = change.old_value or ""
        if re.fullmatch(r"[\d\s.,%()]+", old):              # a bare figure ("4.5%") names nothing: use the target
            old = ""
        short = (old or re.split(r"\s+in\s+", target, maxsplit=1, flags=re.I)[0]).strip() or target
        return f"Ingredients — {short[:1].lower() + short[1:]}"
    return target[:1].upper() + target[1:]


def _new_value(change: EmailChange, current: str) -> str:
    """What the matched phrase becomes, keeping the artwork's style (case, '480g' spacing, '(1%)')."""
    if change.action == "leave_empty":
        return LEAVE_EMPTY_BARCODE if change.theme == "barcode" else "LEAVE EMPTY"
    if change.action == "remove":
        return "REMOVE"
    new = (change.new_value or "").strip()
    if not new:
        return "TBD"
    if change.theme == "weight":
        ws = units.parse_weights(new)
        if ws and units.parse_weights(current):
            return units.format_grams(ws[0].grams, like=units.parse_weights(current)[0].raw)
        return new
    if change.theme != "recipe" and current.isupper() and not new.isupper() and change.old_value \
            and change.old_value.strip().lower() in current.lower():
        return new.upper()                                   # mirror all-caps artwork ("DANCING FISH", "60 TABLETS")
    if change.theme == "recipe" and current and current not in (NONE_ON_PACK, NOT_FOUND):
        new_clean = re.sub(r"\s+only$", "", new, flags=re.I)
        old = (change.old_value or "").strip()
        if old:
            m = next((m for v in units.decimal_variants(old) if (m := re.search(re.escape(v), current, re.I))), None)
            if m:   # replace just the ingredient name / figure, keep e.g. "(1%)" and the artwork's decimal mark
                rep = units.same_decimal_mark(_title_like(m.group(0), new_clean), current)
                return current[:m.start()] + rep + current[m.end():]
        return _title_like(current, new_clean)
    return new


def _weight_statement(ch: EmailChange, element_ids: list[str], by_id: dict[str, ArtworkElement],
                      current: str, new: str) -> tuple[str, str]:
    """A printed weight statement is rewritten as a whole, every unit in place:
    'NET WT 1 LB 2 OZ (18 OZ) (510g)' -> '1 LB 4 OZ (20 OZ) (567g)'. The maths is units.rewrite_weights;
    the email's metric figure decides when it gives both ('20 oz (567g)')."""
    new_g = units.weight_from_text(ch.new_value or "")
    if new_g is None:
        return current, new
    pairs: list[tuple[str, str]] = []
    for i in element_ids:
        text = by_id[i].text
        old_g = units.weight_from_text(ch.old_value or "") or units.weight_from_text(text)
        rw = units.rewrite_weights(text, old_g, new_g) if old_g else None
        if rw is None and old_g and ch.old_value:
            printed = units.weight_from_text(text)            # email's old value differs from the artwork's
            rw = units.rewrite_weights(text, printed, new_g) if printed else None
        if rw:
            pairs.append(rw)
    if not pairs:
        return current, new
    pairs = list(dict.fromkeys(pairs))
    return " / ".join(c for c, _ in pairs), " / ".join(n for _, n in pairs)


def _requested_reason(change: EmailChange, current: str) -> str:
    old = change.old_value or (current if current not in (NONE_ON_PACK, NOT_FOUND) else "")
    new = change.new_value or ""
    if change.action == "leave_empty":
        return "The new value is not available yet; keep the space empty (no placeholder, no old value)."
    if change.action == "remove":
        return f"The email asks to remove this ({change.target_description})."
    if change.action == "add":
        return f"New copy requested: add \u201c{new}\u201d."
    if change.theme == "weight":
        return f"Pack size changes from {old} to {new}."
    if change.theme == "recipe":
        if change.old_value:
            return f"{change.old_value[:1].upper() + change.old_value[1:]} is replaced by {new}."
        return f"Recipe now uses {new}."
    if change.theme == "copy":
        return f"Marketing is replacing the {change.target_description.lower()}."
    return f"Requested in the email: {change.action.replace('_', ' ')} {change.target_description}."


def _graphic_rows(ch: EmailChange, graphic_ids: list[str], confidence: float,
                  by_id: dict[str, ArtworkElement]) -> list[BriefRow]:
    """A logo or certification mark is redrawn or removed by the designer, not retyped: its own row."""
    if not graphic_ids:
        return []
    labels = " / ".join(dict.fromkeys(by_id[i].text for i in graphic_ids))
    if ch.action == "remove":
        new = "Remove the mark"
    elif ch.new_value:
        new = f"Update the artwork: {ch.new_value}"
    else:
        new = "Review the artwork"
    return [BriefRow(id="", origin="requested", theme=ch.theme, element="Logo / mark (artwork)", current_value=labels,
                     new_value=new, location=_location(graphic_ids, by_id), element_ids=graphic_ids,
                     reason=f"The {ch.target_description.lower()} change also affects this graphic.",
                     source=_email_source(ch), match_method="adjudicated", confidence=round(min(confidence, 0.85), 2),
                     flags=["graphic_artwork"] + (["multiple_occurrences"] if len(graphic_ids) > 1 else []))]


_QUALIFIERS = r"(?:certified|100\s*%|made\s+with|contains)"


def _subject_words(ch: EmailChange) -> list[str]:
    """The words naming what is removed ("organic certification" -> ["organic", "certification"])."""
    stop = {"the", "and", "our", "all", "its", "from", "pack", "claim", "line", "text", "copy", "badge", "logo"}
    return [w for w in re.findall(r"[a-z]+", (ch.target_description or ch.old_value or "").lower())
            if len(w) >= 3 and w not in stop]


def _is_concept_removal(ch: EmailChange, phrases: list[str]) -> bool:
    """'Remove our organic certification': the email's words are not printed as such; the subject
    ('organic') appears inside other copy, which must be edited rather than deleted."""
    if ch.action != "remove" or not ch.old_value or not phrases:
        return False
    return not any(ch.old_value.strip().lower() in p.lower() for p in phrases)


def _remove_subject(text: str, words: list[str]) -> str | None:
    """Text with the subject removed — the whole phrase first ("GMO free"), then single words — plus a
    qualifier such as 'certified', tidied. None if the subject is not in the text."""
    phrases = ([r"\W+".join(re.escape(w) for w in words)] if len(words) > 1 else []) + [re.escape(w) for w in words]
    for w in phrases:
        pattern = rf"(?:\b{_QUALIFIERS}\s+)?\b{w}\b[ \t]*,?[ \t]*"
        if re.search(pattern, text, re.I):
            out = re.sub(pattern, "", text, count=1, flags=re.I)
            out = re.sub(r"\s{2,}", " ", out).replace(" ,", ",").strip(" ,")
            return out[:1].upper() + out[1:] if text[:1].isupper() else out
    return None


_ELEMENT_WORDS = re.compile(r"\b(badge|logo|line|mark|seal|symbol|icon|flash|sticker|stamp|roundel|banner)\b", re.I)


def _concept_removal_rows(ch: EmailChange, element_ids: list[str], loc: Locator,
                          by_id: dict[str, ArtworkElement]) -> list[BriefRow]:
    """One row per place the subject is printed.
    'Lose the organic certification' (a fact changes): every mention is edited, REMOVE if nothing remains.
    'Drop the GMO free badge' (names an element): the element that IS the subject -> REMOVE; other copy that
    merely mentions it becomes an informational check — the email did not ask to change it."""
    words = _subject_words(ch)
    element_only = bool(_ELEMENT_WORDS.search(f"{ch.old_value} {ch.target_description}"))
    rows: list[BriefRow] = []
    for i in element_ids:
        el = by_id[i]
        in_list = el.search_text.startswith("ingredient")
        base = (loc.matched_text.get(i) or el.text) if in_list else el.text   # list item vs whole statement
        edited = _remove_subject(base, words)
        is_the_element = edited is not None and len(edited.strip(" ,.!-")) <= 2
        if element_only and not is_the_element:
            m = re.search(r"\W+".join(re.escape(w) for w in words), base, re.I)
            subject = m.group(0) if m else " ".join(words)       # as printed ("GMO free")
            rows.append(BriefRow(
                id="", origin="requested", theme=ch.theme, element=f"Other mention of “{subject}”",
                current_value=base, new_value=f"Also states “{subject}” — confirm whether to keep",
                location=_location([i], by_id), element_ids=[i],
                reason=f"The email removes the {ch.target_description}; this copy makes the same claim.",
                source=_email_source(ch), match_method=loc.match_method, confidence=round(loc.confidence, 2),
                flags=["concept_removal", "informational"]))
            continue
        rows.append(BriefRow(
            id="", origin="requested", theme=ch.theme,
            element="Ingredient list" if in_list else (
                f"{ch.target_description[:1].upper()}{ch.target_description[1:]}" if is_the_element
                else f"{ch.target_description[:1].upper()}{ch.target_description[1:]} — wording"),
            current_value=base, new_value=edited if edited and edited != base else "REMOVE",
            location=_location([i], by_id), element_ids=[i],
            reason=f"The email removes {ch.target_description}; this text still states it.",
            source=_email_source(ch), match_method=loc.match_method, confidence=round(loc.confidence, 2),
            flags=["concept_removal"]))
    return rows


def _requested_rows(changes: list[EmailChange], locators: dict[str, Locator], conflicts: list[Conflict],
                    answers: dict[str, str], by_id: dict[str, ArtworkElement]) -> list[BriefRow]:
    rows: list[BriefRow] = []
    made: list[tuple[BriefRow, EmailChange]] = []          # requested row -> the change it came from
    for ch in changes:
        loc = locators.get(ch.id)
        flags: list[str] = []
        ch_conflicts = [k for k in conflicts if k.change_id == ch.id]
        answer_of = {k.kind: answers.get(k.id, k.default_option) for k in ch_conflicts}

        if loc is None or loc.not_found:
            decision = answer_of.get("not_found", "Skip this change")
            if decision.lower().startswith("skip"):
                continue                                        # user chose not to brief it
            element_ids: list[str] = []
            current = NONE_ON_PACK if "add" in decision.lower() else NOT_FOUND
            confidence, method = 0.3, "none"
            flags.append("not_found")
        else:
            element_ids = list(loc.element_ids)
            ambiguous = answer_of.get("ambiguous")
            if ambiguous and ambiguous.startswith("Only"):
                chosen = re.findall(r"\((E\d+)\)", ambiguous)
                element_ids = [i for i in element_ids if i in chosen] or element_ids
            graphic_ids = [i for i in element_ids if i in by_id and by_id[i].kind == "graphic"]
            element_ids = [i for i in element_ids if i not in graphic_ids]      # copy edits; graphics get own rows
            rows += _graphic_rows(ch, graphic_ids, loc.confidence, by_id)
            phrases = [loc.matched_text.get(i) or by_id[i].text for i in element_ids if i in by_id]
            if _is_concept_removal(ch, phrases):
                rows += _concept_removal_rows(ch, element_ids, loc, by_id)
                continue
            if graphic_ids and not element_ids:
                continue                                        # only graphics matched: their rows say it all
            current = " / ".join(dict.fromkeys(p for p in phrases if p)) or NONE_ON_PACK
            if ch.theme == "barcode":
                current = "Current barcode"
            confidence, method = loc.confidence, loc.match_method
            if len(element_ids) > 1:
                flags.append("multiple_occurrences")
            if ch.action == "add" and not element_ids:
                current = NONE_ON_PACK                          # new copy: nothing printed today
                flags.append("new_element")

        new = _new_value(ch, current)
        if ch.theme == "weight" and element_ids:
            current, new = _weight_statement(ch, element_ids, by_id, current, new)
        reason = _requested_reason(ch, current)
        source = _email_source(ch)
        origin: RowOrigin = "requested"

        # Apply the user's conflict resolutions.
        mismatch = answer_of.get("value_mismatch")
        if mismatch and "outdated" in mismatch.lower():
            flags.append("artwork_outdated")
            reason += " The artwork's printed value differs from the email; it is flagged as outdated."
        sheet = next((k for k in ch_conflicts if k.kind == "sheet_vs_artwork"), None)
        if sheet is not None:
            choice = answers.get(sheet.id, sheet.default_option)
            pct = re.search(r"\((\d+(?:\.\d+)?)%\)", choice)
            if "sheet" in choice.lower() and pct:
                new = re.sub(r"\(\s*\d+(?:\.\d+)?\s*%\s*\)", f"({pct.group(1)}%)", new) if "%" in new else new
                origin = "from_answer"
                source += f" + answer to {sheet.id}"
                flags.append("percentage_from_content_sheet")
            elif re.search(r"\(\s*\d+(?:\.\d+)?\s*%\s*\)", new):
                flags.append("percentage_to_confirm")
        fidelity = next((k for k in ch_conflicts if k.kind == "text_fidelity"), None)
        if fidelity is not None and "exact characters" in answers.get(fidelity.id, fidelity.default_option).lower():
            quoted = fidelity.evidence.get("email", "")
            if quoted:
                new = quoted
        if ch.theme == "barcode" and "pending" in (answers.get("Q-BARCODE") or "").lower():
            new = "LEAVE EMPTY — show a 'barcode pending' marker on proofs only; keep space and quiet zone"
            source += " + answer to Q-BARCODE"

        location = _add_location(ch) if ch.action == "add" and not element_ids else _location(element_ids, by_id)
        rows.append(BriefRow(
            id="", origin=origin, theme=ch.theme, element=_element_name(ch, _in_ingredients(element_ids, by_id)),
            current_value=current, new_value=new, location=location,
            element_ids=element_ids, reason=reason, source=source, match_method=method,
            confidence=round(confidence, 2), flags=flags))
        made.append((rows[-1], ch))
    return _merge_shared_elements(rows, made, by_id)


def _merge_shared_elements(rows: list[BriefRow], made: list[tuple[BriefRow, EmailChange]],
                           by_id: dict[str, ArtworkElement]) -> list[BriefRow]:
    """Two requested edits to ONE element (DANGER -> WARNING and PELIGRO -> AVISO on 'DANGER-PELIGRO')
    become one row per element with every edit applied ('WARNING-AVISO'). Two half-rows would each
    show a new value that undoes the other's edit."""
    edits: dict[str, list[tuple[BriefRow, EmailChange]]] = {}
    for row, ch in made:
        if ch.action != "replace" or not ch.old_value or not ch.new_value or ch.theme in ("weight", "barcode"):
            continue
        for i in row.element_ids:
            if i in by_id and by_id[i].kind == "text" and find_phrase(ch.old_value, by_id[i].text):
                edits.setdefault(i, []).append((row, ch))
    merged: list[BriefRow] = []
    emptied: set[int] = set()                                # rows that gave an element to a merged row
    for eid, pairs in edits.items():
        if len({id(r) for r, _ in pairs}) < 2:
            continue
        text = by_id[eid].text
        spans = [(find_phrase(ch.old_value or "", text), ch) for _, ch in pairs]
        spans = sorted(((sp, ch) for sp, ch in spans if sp), key=lambda t: t[0][0])
        start, end = spans[0][0][0], max(sp[1] for sp, _ in spans)
        new, pos = [], start
        for (s0, s1), ch in spans:
            if s0 < pos:
                continue                                    # overlapping edits: keep the first
            old = text[s0:s1]
            rep = (ch.new_value or "").strip()
            new.append(text[pos:s0] + (rep.upper() if old.isupper() and not rep.isupper() else rep))
            pos = s1
        new.append(text[pos:end])
        first = pairs[0][0]
        for row, _ in pairs:                                 # this element now lives in the merged row
            row.element_ids = [i for i in row.element_ids if i != eid]
            emptied.add(id(row))
        merged.append(first.model_copy(update={
            "element": " + ".join(dict.fromkeys(r.element for r, _ in pairs)),
            "current_value": text[start:end], "new_value": "".join(new), "element_ids": [eid],
            "location": _location([eid], by_id),
            "reason": " ".join(dict.fromkeys(r.reason for r, _ in pairs)),
            "source": " + ".join(dict.fromkeys(r.source for r, _ in pairs)),
            "flags": sorted({f for r, _ in pairs for f in r.flags if f != "multiple_occurrences"} | {"combined_edits"}),
        }))
    kept: list[BriefRow] = []
    for row in rows:
        if id(row) in emptied:
            if not row.element_ids:
                continue                                     # all its elements moved into merged rows
            # Re-describe what is left: its location and the printed phrases still in it.
            row.location = _location(row.element_ids, by_id)
            left = [p for p in row.current_value.split(" / ") if any(p in by_id[i].text for i in row.element_ids)]
            row.current_value = " / ".join(dict.fromkeys(left)) or row.current_value
            if len(row.element_ids) == 1:
                row.flags = [f for f in row.flags if f != "multiple_occurrences"]
        kept.append(row)
    return kept + merged


_PANEL_WORDS = re.compile(r"\b(front|back|left|right|side|top|bottom|base|lid)\b", re.I)


def _add_location(change: EmailChange) -> str:
    """Where new copy goes, from the email's own words ("a flash on the front" -> Front panel)."""
    m = _PANEL_WORDS.search(f"{change.target_description} {change.source_quote}")
    where = f"{m.group(1).capitalize()} panel" if m else "Panel to be decided"
    return f"{where} — new element, designer to place"


def _in_ingredients(element_ids: list[str], by_id: dict[str, ArtworkElement]) -> bool:
    return any(by_id[i].search_text.startswith("ingredient") for i in element_ids if i in by_id)


# ---------------------------------------------------------------- implied rows
def _implied_theme(imp: ImpliedChange, changes: dict[str, EmailChange]) -> str:
    for prefix, theme in _RULE_THEME.items():
        if imp.rule_id.startswith(prefix):
            return theme
    trig = changes.get(imp.trigger_change_id or "")
    return trig.theme if trig else "other"


def _implied_rows(implied: list[ImpliedChange], changes: dict[str, EmailChange], conflicts: list[Conflict],
                  answers: dict[str, str], question_defaults: dict[str, str],
                  by_id: dict[str, ArtworkElement]) -> list[BriefRow]:
    rows: list[BriefRow] = []
    for imp in implied:
        current, new, reason = imp.current_value, imp.new_value, imp.reason
        flags = ["informational"] if imp.informational else []
        origin: RowOrigin = "ai_suggested" if imp.origin == "ai_suggested" else "implied"
        source = "AI suggestion — please confirm" if origin == "ai_suggested" else f"Rule {imp.rule_id}"

        if imp.element.endswith(ADD_SUFFIX):
            current = NONE_ON_PACK                           # an addition: nothing is printed today
            source += f" (computed from {changes[imp.trigger_change_id].new_value})" \
                if imp.trigger_change_id in changes and changes[imp.trigger_change_id].new_value else ""

        # Question this row depends on (rule key = question id).
        qid = imp.needs_question or {"R-WEIGHT-03": "Q-SERVING", "R-ING-04": "Q-SUGARS", "R-ING-01": "Q-ING-POSITION",
                                     "R-WEIGHT-05": "Q-CARTON"}.get(imp.rule_id)
        answer = _answered(qid, answers)
        if qid and answer is not None:
            source += f" + answer to {qid}"
            if answer == question_defaults.get(qid):
                flags.append("default_applied")
            if qid == "Q-CARTON" and answer.lower().startswith("same"):
                new, reason = "No change — same carton", reason + " The reviewer confirmed the carton stays the same."
            elif qid == "Q-CARTON" and answer.lower().startswith("new"):
                new = "New carton / dieline — get the new dieline from the packaging team before artwork"
                flags = [f for f in flags if f != "informational"]
            elif qid == "Q-ING-POSITION" and answer.lower().startswith("different"):
                new = re.sub(r"\(position.*?\)", "(new position by weight — confirm with R&D)", new)
            elif qid == "Q-SUGARS" and "have the new values" in answer.lower():
                flags.append("values_pending_from_user")

        # Claim conflict resolution (e.g. NO ADDED SUGAR): Remove / Keep / Flag.
        claim = next((k for k in conflicts if k.kind == "claim_conflict"
                      and set(k.element_ids) == set(imp.element_ids)), None)
        if claim is not None:
            choice = answers.get(claim.id, claim.default_option)
            source += f" / conflict {claim.id}"
            if choice.lower().startswith("remove"):
                new, origin = "REMOVE", "from_answer"
            elif choice.lower().startswith("keep"):
                new, origin = "No change — keep the claim (reviewer decision)", "from_answer"
                flags.append("informational")

        rows.append(BriefRow(
            id="", origin=origin, theme=_implied_theme(imp, changes), element=imp.element, current_value=current,
            new_value=new, location=_location(imp.element_ids, by_id), element_ids=list(imp.element_ids),
            reason=reason, source=source, rule_id=imp.rule_id, confidence=round(imp.confidence, 2),
            flags=list(dict.fromkeys(flags))))
    return rows


# ---------------------------------------------------------------- Do-Not-Change
_NUTRITION = re.compile(r"nutrition|daily value|amount per serving|serving|calories|kcal|\bkj\b|energy|vitamin|calcium|"
                        r"\biron\b|potassium|protein|carbohydrate|fib(?:re|er)|sodium|cholesterol|saturat|trans fat|"
                        r"sugars?|\bfat\b|\bsalt\b|typical values|per 100")
_CLAIMS = re.compile(r"organic|gmo|vegan|vegetarian|gluten|dairy|free\b|oven baked|baked|certified|recycl|"
                     r"no added|natural|kosher|halal|fair ?trade|non[- ]gmo|whole ?grain|high[- ]grain")
_PRODUCER = re.compile(r"(?:produced|manufactured|made|distributed|packed)\s+(?:by|for)\s+(.+)", re.I)
_GENERIC_BRAND_WORDS = {"co", "company", "ltd", "inc", "llc", "gmbh", "the", "and", "foods", "by"}
# Words the vision pass uses to describe a brand graphic ("Dancing Fish Logo: DANCING FISH ... logo mascot").
_MARK_WORDS = {"logo", "wordmark", "mark", "brand", "mascot", "fish", "character", "emblem"}


def _brand_words(elements: list[ArtworkElement]) -> set[str]:
    """Brand name words from the producer line ('PRODUCED BY DANCING FISH GRANOLA CO.')."""
    for e in elements:
        m = _PRODUCER.search(e.text)
        if m:
            return {w for w in re.findall(r"[a-z]+", m.group(1).lower()) if w not in _GENERIC_BRAND_WORDS}
    return set()


def _near(a: ArtworkElement, b: ArtworkElement, margin: float = 8.0) -> bool:
    """Boxes touch or are within `margin` points of each other (same page and panel)."""
    if a.page != b.page or a.panel != b.panel:
        return False
    return not (a.bbox.x1 + margin < b.bbox.x0 or b.bbox.x1 + margin < a.bbox.x0 or
                a.bbox.y1 + margin < b.bbox.y0 or b.bbox.y1 + margin < a.bbox.y0)


def do_not_change(rows: Iterable[BriefRow], elements: list[ArtworkElement]) -> list[DoNotChange]:
    """Every element no actionable row touches, each in exactly one group (first matching group wins)."""
    actionable = {i for r in rows if r.status != "rejected" and "informational" not in r.flags for i in r.element_ids}
    touched = {i for r in rows if r.status != "rejected" for i in r.element_ids}
    changed_els = [e for e in elements if e.id in actionable and e.kind != "barcode"]
    brand = _brand_words(elements)
    used: set[str] = set()
    groups: list[DoNotChange] = []

    def add(group: str, note: str, pred: Callable[[ArtworkElement], bool] | None) -> None:
        got = [e for e in elements if e.id not in used and e.id not in touched and pred is not None and pred(e)]
        if group == "Barcode quiet zone":       # always listed, even when a row says LEAVE EMPTY
            got = [e for e in elements if e.kind == "barcode"]
        if got:
            used.update(e.id for e in got)
            groups.append(DoNotChange(group=group, element_ids=[e.id for e in got],
                                      items=[" ".join(e.text.split())[:60] for e in got], note=note))

    def words(e: ArtworkElement) -> set[str]:
        # The printed / labelled words only: a vision graphic's search_text also holds a free-text
        # description of the picture ("cartoon fish dancing"), which must not decide its group.
        return set(re.findall(r"[a-z]+", e.text.lower()))

    add("Dieline and print marks", "Fold lines, orientation and plate marks are production marks, not artwork.",
        lambda e: e.kind == "dieline")
    add("Barcode quiet zone", "Keep the barcode space, size and quiet zone exactly as they are.", None)
    add("Adjacent to a change — do not move", "These sit right next to an element that changes; keep their "
        "position and size when re-flowing the changed copy.",
        lambda e: e.kind in ("text", "graphic") and any(_near(e, c) for c in changed_els))
    add("Brand identity", "Brand name, wordmarks and producer line stay as they are.",
        lambda e: e.kind in ("text", "graphic") and bool(brand) and bool(words(e) & brand)   # >= 1 brand word
        and (words(e) <= brand | _GENERIC_BRAND_WORDS | _MARK_WORDS | {"produced", "by"}
             or bool(_PRODUCER.search(e.text))))
    add("Nutrition (other values)", "Only the nutrition rows listed in the brief change.",
        lambda e: e.kind == "text" and bool(_NUTRITION.search(e.search_text) or _NUTRITION.search(
            re.sub(r"(?<=\w) (?=\w\b)", "", e.search_text))))
    add("Claims and certifications", "Other claims, certification marks and recycling symbols stay unchanged.",
        lambda e: e.kind in ("text", "graphic") and bool(_CLAIMS.search(e.search_text)))
    add("Product identity", "Product name, flavour, headline copy and photography stay unchanged.",
        lambda e: e.kind == "image" or (e.kind == "text" and e.font_size >= 11))
    add("Other copy and marks", "All other text, logos and icons stay exactly as printed.",
        lambda e: e.kind in ("text", "graphic"))
    return groups


# ---------------------------------------------------------------- public API
def assemble(changes: list[EmailChange], locators: list[Locator], implied: list[ImpliedChange],
             conflicts: list[Conflict], answers: dict[str, str], elements: list[ArtworkElement],
             question_defaults: dict[str, str] | None = None) -> tuple[list[BriefRow], list[DoNotChange]]:
    """Six-column rows + Do-Not-Change groups. `question_defaults` (question id -> default answer)
    lets rows whose answer equals the default carry the `default_applied` flag."""
    by_id = {e.id: e for e in elements}
    loc_by_change = {l.change_id: l for l in locators}
    change_by_id = {c.id: c for c in changes}
    rows = (_requested_rows(changes, loc_by_change, conflicts, answers, by_id)
            + _implied_rows(implied, change_by_id, conflicts, answers, question_defaults or {}, by_id))

    origin_rank = {"requested": 0, "from_answer": 1, "implied": 1, "ai_suggested": 2, "manual": 3}
    rows.sort(key=lambda r: (THEME_ORDER.index(r.theme) if r.theme in THEME_ORDER else len(THEME_ORDER),
                             "informational" in r.flags, origin_rank.get(r.origin, 9)))
    for i, r in enumerate(rows, 1):
        r.id = f"R{i}"
    return rows, do_not_change(rows, elements)
