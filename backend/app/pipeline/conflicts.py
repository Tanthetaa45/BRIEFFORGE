"""
WHAT THIS FILE IS FOR
  Reconciliation: compares what the email says, what the artwork shows and what the content sheet
  says, and produces Conflicts (value mismatch, not found, ambiguous, sheet vs artwork, overlapping
  instructions, text fidelity, claim conflict) and at most 6 Questions for information nobody gave
  us. Every conflict carries evidence and a default option; every question has a default and a
  one-line reason. Re-run after the user answers, until nothing blocking remains.

WHERE IT SITS IN THE WORKFLOW
  graph node `reconcile`: changes, locators, implied, elements, sheet, answers
      -> reconcile() -> state.conflicts, state.questions
      -> has_blocking()? yes -> ask_user interrupt (graph pauses) -> answers -> reconcile again
                         no  -> assemble

ON THE FRONTEND
  Step 2 "Check": the Conflicts tab ("Email says / Artwork says" cards with one-click options) and
  the Questions tab (cards with a reason and a pre-selected default, plus "Continue with defaults").

Owner: Shivang. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import re

from .. import config
from ..knowledge import units
from ..models import ArtworkElement, Conflict, EmailChange, ImpliedChange, Locator, Question
from .extract import normalize, panel_label
from .locator import _split_top_level_segments, _word_boundary_match

_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_SERVING_NUM_RE = re.compile(r"serving\s+size\s*:?\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)", re.I)


def _find_sweeteners_on_pack(elements: list[ArtworkElement], new_sweetener: str) -> str:
    """Collect sweetener/sugar phrases visible in ingredient blocks for claim_conflict evidence."""
    sweet_terms = ("honey", "sugar", "syrup", "agave", "molasses", "nectar", "dextrose", "fructose")
    found: list[str] = []
    for el in elements:
        if el.kind == "text" and el.search_text.startswith("ingredients"):
            for seg in _split_top_level_segments(el.text):
                s_low = seg.lower()
                if any(t in s_low for t in sweet_terms):
                    found.append(seg)
    if new_sweetener and new_sweetener.lower() not in " ".join(found).lower():
        found.append(f"(plus new {new_sweetener})")
    return ", ".join(found) if found else "sweeteners in recipe"


def _extract_sheet_ingredient_match(sheet_ingredients: str, needle: str) -> str | None:
    """Find the ingredient segment in the content sheet matching `needle`."""
    needle_norm = normalize(needle)
    if not needle_norm:
        return None
    for seg in _split_top_level_segments(sheet_ingredients):
        if _word_boundary_match(needle_norm, normalize(seg)):
            return seg
    return None


def reconcile(
    changes: list[EmailChange],
    locators: list[Locator],
    implied: list[ImpliedChange],
    elements: list[ArtworkElement],
    sheet: dict | None,
    answers: dict[str, str],
    email_text: str = "",
) -> tuple[list[Conflict], list[Question]]:
    """Compare email, artwork and content sheet; emit Conflicts and up to MAX_QUESTIONS Questions.
    `email_text` (optional) shows how the email itself wrote quoted copy, for the text-fidelity question."""
    el_map = {e.id: e for e in elements}
    change_map = {c.id: c for c in changes}
    loc_map = {l.change_id: l for l in locators}

    conflicts: list[Conflict] = []
    k_seq = 1

    def next_k() -> str:
        nonlocal k_seq
        kid = f"K{k_seq}"
        k_seq += 1
        return kid

    # 1. Not-found, value mismatch, ambiguous, text fidelity, and sheet-vs-artwork per change.
    for ch in changes:
        loc = loc_map.get(ch.id)
        if loc is None or loc.not_found:
            target = ch.old_value or ch.target_description
            conflicts.append(
                Conflict(
                    id=next_k(),
                    change_id=ch.id,
                    kind="not_found",
                    description=f"Could not find '{target}' on the artwork.",
                    evidence={"email": ch.source_quote, "target": target},
                    element_ids=[],
                    options=["Skip this change", "Point me to it in viewer", "Add as new element"],
                    default_option="Skip this change",
                    blocking=True,
                )
            )
            continue

        art_texts = [loc.matched_text.get(eid) or el_map[eid].text for eid in loc.element_ids if eid in el_map]
        art_joined = " / ".join(dict.fromkeys(art_texts))

        # Weight value_mismatch: email "from X g" disagrees with artwork weight.
        if ch.theme == "weight" and ch.old_value:
            email_ws = units.parse_weights(ch.old_value)
            art_ws = units.parse_weights(art_joined)
            if email_ws and art_ws and abs(email_ws[0].grams - art_ws[0].grams) > 1.0:
                art_disp = art_ws[0].raw
                conflicts.append(
                    Conflict(
                        id=next_k(),
                        change_id=ch.id,
                        kind="value_mismatch",
                        description=f"Email says '{ch.old_value}', but artwork shows '{art_disp}'.",
                        evidence={"email": ch.source_quote, "artwork": art_disp},
                        element_ids=loc.element_ids,
                        options=[f"Use artwork value ({art_disp})", "Flag artwork as outdated"],
                        default_option=f"Use artwork value ({art_disp})",
                        blocking=True,
                    )
                )

        # Ambiguous multiple occurrences when confidence is uncertain or adjudicated.
        if loc.multiple_occurrences and (loc.confidence < 0.85 or loc.match_method == "adjudicated"):
            occ_opts = ["Apply to all occurrences"] + [
                f"Only {panel_label(el_map[eid].panel)} ({eid})"
                for eid in loc.element_ids if eid in el_map
            ]
            conflicts.append(
                Conflict(
                    id=next_k(),
                    change_id=ch.id,
                    kind="ambiguous",
                    description=f"'{ch.target_description}' matched multiple places on the pack; confirm which occurrences apply.",
                    evidence={"email": ch.source_quote, "artwork": art_joined},
                    element_ids=loc.element_ids,
                    options=occ_opts,
                    default_option="Apply to all occurrences",
                    blocking=True,
                )
            )

        # Sheet vs artwork for recipe ingredients (e.g. Honey 1% on artwork vs Honey 9% in sheet).
        if sheet and ch.theme == "recipe" and "ingredients" in sheet:
            needle = ch.old_value or ""
            sheet_ing_val = str(sheet["ingredients"].get("value", ""))
            sheet_ing_cell = str(sheet["ingredients"].get("cell", ""))
            sheet_seg = _extract_sheet_ingredient_match(sheet_ing_val, needle)
            if sheet_seg and art_texts:
                art_seg = art_texts[0]
                if normalize(sheet_seg) != normalize(art_seg):
                    art_pct_m = _PCT_RE.search(art_seg)
                    sheet_pct_m = _PCT_RE.search(sheet_seg)
                    art_label = f"{art_pct_m.group(1)}%" if art_pct_m else art_seg
                    sheet_label = f"{sheet_pct_m.group(1)}%" if sheet_pct_m else sheet_seg
                    if art_pct_m and sheet_pct_m and art_pct_m.group(1) != sheet_pct_m.group(1):
                        desc = f"{needle.capitalize()} percentage differs: content sheet says {sheet_label}, artwork says {art_label}."
                    else:
                        desc = f"Content sheet and artwork differ on '{needle}': sheet says '{sheet_seg}', artwork says '{art_seg}'."
                    conflicts.append(
                        Conflict(
                            id=next_k(),
                            change_id=ch.id,
                            kind="sheet_vs_artwork",
                            description=desc,
                            evidence={"artwork": art_seg, "sheet": sheet_seg, "sheet_cell": sheet_ing_cell},
                            element_ids=loc.element_ids,
                            options=[f"Trust artwork ({art_label})", f"Trust content sheet ({sheet_label})"],
                            default_option=f"Trust artwork ({art_label})",
                            blocking=False,
                        )
                    )

        # Text fidelity (mixed/curly quotes on copy edits).
        # Only typographic (curly) quotes in the email raise it: they may be meant to be printed. Plain
        # straight quotes just delimit the copy in an email and are never part of it.
        if ch.theme == "copy" and ch.new_value:
            nv = ch.new_value
            sq = f"{ch.source_quote or ''} {email_text}"         # the copy may sit outside the short quote
            curly = re.search("[“‘]" + re.escape(nv) + "[”’]", sq)
            if curly or any(q in nv for q in "“”‘’"):
                ev_str = curly.group(0) if curly else nv              # exactly as the email wrote it
                conflicts.append(
                    Conflict(
                        id=next_k(),
                        change_id=ch.id,
                        kind="text_fidelity",
                        description="Email uses straight quotes around the old line and curly quotes or punctuation around the copy change.",
                        evidence={"email": ev_str},
                        element_ids=loc.element_ids,
                        options=["Use the exact characters from the email", "Use plain text without quotes"],
                        default_option="Use plain text without quotes",
                        blocking=False,
                    )
                )

    # 2. Sheet vs artwork on net weight (if sheet net_weight disagrees with artwork weight).
    if sheet and "net_weight" in sheet:
        sw = units.parse_weights(str(sheet["net_weight"].get("value", "")))
        for ch in changes:
            if ch.theme == "weight" and ch.id in loc_map and not loc_map[ch.id].not_found:
                loc = loc_map[ch.id]
                art_str = " ".join(loc.matched_text.values())
                aw = units.parse_weights(art_str)
                if sw and aw and abs(sw[0].grams - aw[0].grams) > 1.0:
                    conflicts.append(
                        Conflict(
                            id=next_k(),
                            change_id=ch.id,
                            kind="sheet_vs_artwork",
                            description=f"Net weight differs: content sheet says '{sw[0].raw}', artwork says '{aw[0].raw}'.",
                            evidence={
                                "artwork": aw[0].raw,
                                "sheet": sw[0].raw,
                                "sheet_cell": str(sheet["net_weight"].get("cell", "")),
                            },
                            element_ids=loc.element_ids,
                            options=[f"Trust artwork ({aw[0].raw})", f"Trust content sheet ({sw[0].raw})"],
                            default_option=f"Trust artwork ({aw[0].raw})",
                            blocking=False,
                        )
                    )

    # 3. Overlapping instructions: two changes hitting the same element + matched phrase with different new values.
    target_claims: dict[tuple[str, str], list[EmailChange]] = {}
    for ch in changes:
        loc = loc_map.get(ch.id)
        if not loc or loc.not_found:
            continue
        for eid in loc.element_ids:
            phrase = normalize(loc.matched_text.get(eid, ""))
            target_claims.setdefault((eid, phrase), []).append(ch)
    for (eid, _), group in target_claims.items():
        if len(group) > 1:
            distinct_new = {normalize(c.new_value or c.action) for c in group}
            if len(distinct_new) > 1:
                conflicts.append(
                    Conflict(
                        id=next_k(),
                        change_id=group[0].id,
                        kind="instruction_overlap",
                        description=f"Multiple instructions ({', '.join(c.id for c in group)}) target the same element ({eid}).",
                        evidence={"email": " | ".join(c.source_quote for c in group), "artwork": el_map[eid].text if eid in el_map else ""},
                        element_ids=[eid],
                        options=[f"Keep {c.id}: {c.new_value or c.action}" for c in group],
                        default_option=f"Keep {group[-1].id}: {group[-1].new_value or group[-1].action}",
                        blocking=True,
                    )
                )

    # 4. Claim conflict from R-ING-06 implied changes (e.g. NO ADDED SUGAR vs honey/date syrup).
    for imp in implied:
        if imp.rule_id == "R-ING-06":
            trig = change_map.get(imp.trigger_change_id or "")
            new_sw = (trig.new_value or "") if trig else ""
            ing_ev = _find_sweeteners_on_pack(elements, new_sw)
            conflicts.append(
                Conflict(
                    id=next_k(),
                    change_id=imp.trigger_change_id,
                    kind="claim_conflict",
                    description=f"Artwork claims '{imp.current_value}' while the recipe contains sweeteners ({ing_ev}).",
                    evidence={"artwork": imp.current_value, "ingredients": ing_ev},
                    element_ids=imp.element_ids,
                    options=["Flag for regulatory review", "Remove the claim", "Keep the claim"],
                    default_option="Flag for regulatory review",
                    blocking=True,
                )
            )

    # 5. Follow-up questions (capped at MAX_QUESTIONS = 6).
    # Question IDs use the rule pack's question keys (Q-SERVING, Q-SUGARS, Q-ING-POSITION, Q-BARCODE, Q-CARTON)
    # as specified in docs/CONTRACTS.md §2.
    questions: list[Question] = []
    seen_qids: set[str] = set()

    # Helper lookups for richer question wording.
    weight_change = next((c for c in changes if c.theme == "weight"), None)
    new_weight_str = (weight_change.new_value or "new weight") if weight_change else "new weight"
    new_weight_ws = units.parse_weights(new_weight_str)
    new_grams = new_weight_ws[0].grams if new_weight_ws else None

    sweetener_change = next(
        (c for c in changes if c.theme == "recipe" and any(w in (c.old_value or "").lower() + (c.new_value or "").lower()
         for w in ("honey", "sugar", "syrup", "sweetener"))),
        None,
    )
    recipe_change = sweetener_change or next((c for c in changes if c.theme == "recipe" and c.action in ("replace", "remove")), None)

    # Group implied items by rule_id so multi-element rules (e.g. 3 sugar rows for R-ING-04) map to one question.
    implied_by_rule: dict[str, list[ImpliedChange]] = {}
    for imp in implied:
        implied_by_rule.setdefault(imp.rule_id, []).append(imp)

    for imp in implied:
        if len(questions) >= config.MAX_QUESTIONS:
            break
        # Keep Q-SERVING in questions even after ripple clears needs_question once answered,
        # so the reviewer can still change their serving-size answer during review.
        keep_serving = imp.rule_id == "R-WEIGHT-03" and "Q-SERVING" in answers
        if not imp.needs_question and not keep_serving and imp.rule_id != "R-BAR-01":
            continue

        if imp.rule_id == "R-WEIGHT-03" and "Q-SERVING" not in seen_qids:
            seen_qids.add("Q-SERVING")
            serving_el = next((el_map[eid] for eid in imp.element_ids if eid in el_map), None)
            m_serv = _SERVING_NUM_RE.search(serving_el.text) if serving_el else None
            if m_serv:
                s_num, s_unit = m_serv.group(1), m_serv.group(2)
                if not s_unit:
                    rounded_opt = (
                        f"{s_num} g, round to '{units.servings_string(new_grams, float(s_num)).replace(' servings per container', '')}'"
                        if new_grams
                        else f"{s_num} g, round per FDA rules"
                    )
                    prompt = f"The serving size reads '{s_num}' with no unit. Is it {s_num} g, and should servings be rounded?"
                else:
                    rounded_opt = (
                        f"{s_num} {s_unit}, round to '{units.servings_string(new_grams, float(s_num)).replace(' servings per container', '')}'"
                        if new_grams
                        else f"{s_num} {s_unit}, round per FDA rules"
                    )
                    prompt = f"Confirm serving size ({s_num} {s_unit}) and rounding for servings per container?"
                questions.append(
                    Question(
                        id="Q-SERVING",
                        prompt=prompt,
                        why_we_ask="Needed to recalculate servings per container (R-WEIGHT-03).",
                        rule_id="R-WEIGHT-03",
                        answer_type="choice",
                        options=[rounded_opt, "Different serving size"],
                        default=rounded_opt,
                        blocks_rows=[i.id for i in implied_by_rule["R-WEIGHT-03"]],
                    )
                )
            else:
                questions.append(
                    Question(
                        id="Q-SERVING",
                        prompt="What is the serving size (in g), and how should servings per container be rounded?",
                        why_we_ask="Needed to recalculate servings per container (R-WEIGHT-03).",
                        rule_id="R-WEIGHT-03",
                        answer_type="text",
                        options=[],
                        default="Confirm serving size from native art file",
                        blocks_rows=[i.id for i in implied_by_rule["R-WEIGHT-03"]],
                    )
                )

        elif imp.rule_id == "R-ING-04" and "Q-SUGARS" not in seen_qids:
            seen_qids.add("Q-SUGARS")
            new_sw = (sweetener_change.new_value if sweetener_change else None) or "the new sweetener"
            questions.append(
                Question(
                    id="Q-SUGARS",
                    prompt=f"Will Total and Added Sugars change with {new_sw}?",
                    why_we_ask="Nutrition values must come from the lab (R-ING-04).",
                    rule_id="R-ING-04",
                    answer_type="choice",
                    options=["To be supplied by lab (TBD)", "I have the new values"],
                    default="To be supplied by lab (TBD)",
                    blocks_rows=[i.id for i in implied_by_rule["R-ING-04"]],
                )
            )

        elif imp.rule_id == "R-ING-01" and "Q-ING-POSITION" not in seen_qids:
            seen_qids.add("Q-ING-POSITION")
            old_ing = (recipe_change.old_value if recipe_change else None) or "the replaced ingredient"
            new_ing = (recipe_change.new_value if recipe_change else None) or "the new ingredient"
            questions.append(
                Question(
                    id="Q-ING-POSITION",
                    prompt=f"Does {new_ing} keep {old_ing}'s position and declared percentage in the ingredient list?",
                    why_we_ask="Ingredients are ordered by weight (R-ING-01).",
                    rule_id="R-ING-01",
                    answer_type="choice",
                    options=["Keep position, % to be confirmed", "Different position"],
                    default="Keep position, % to be confirmed",
                    blocks_rows=[i.id for i in implied_by_rule["R-ING-01"]],
                )
            )

        elif imp.rule_id == "R-WEIGHT-05" and "Q-CARTON" not in seen_qids:
            seen_qids.add("Q-CARTON")
            questions.append(
                Question(
                    id="Q-CARTON",
                    prompt=f"Does the physical carton size change for the {new_weight_str} fill?",
                    why_we_ask="A larger carton changes the dieline (R-WEIGHT-05).",
                    rule_id="R-WEIGHT-05",
                    answer_type="choice",
                    options=["Not known, flag to packaging team", "Same carton", "New carton"],
                    default="Not known, flag to packaging team",
                    blocks_rows=[i.id for i in implied_by_rule["R-WEIGHT-05"]],
                )
            )

    # Also check rules that matched a change via ripple.matching_rules(change) even if they produced no implied row (e.g. R-BAR-01).
    from . import ripple as ripple_mod
    for ch in changes:
        if len(questions) >= config.MAX_QUESTIONS:
            break
        for rule in ripple_mod.matching_rules(ch):
            if rule.question == "Q-BARCODE" and "Q-BARCODE" not in seen_qids and len(questions) < config.MAX_QUESTIONS:
                seen_qids.add("Q-BARCODE")
                bar_imps = implied_by_rule.get("R-BAR-01", [])
                questions.append(
                    Question(
                        id="Q-BARCODE",
                        prompt="Should the barcode area be blank or show a 'barcode pending' marker on proofs?",
                        why_we_ask="The new code arrives next week (R-BAR-01).",
                        rule_id="R-BAR-01",
                        answer_type="choice",
                        options=["Blank, no placeholder", "Show 'barcode pending' marker"],
                        default="Blank, no placeholder",
                        blocks_rows=[i.id for i in bar_imps] if bar_imps else [ch.id],
                    )
                )

    return conflicts, questions[: config.MAX_QUESTIONS]


def has_blocking(conflicts: list[Conflict], questions: list[Question], answers: dict[str, str]) -> bool:
    """True when at least one blocking conflict is unanswered, or questions exist and no answers have been submitted yet."""
    for c in conflicts:
        if c.blocking and c.id not in answers:
            return True
    if questions and not answers:
        return True
    return False
