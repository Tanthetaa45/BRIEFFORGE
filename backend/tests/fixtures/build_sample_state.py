"""
WHAT THIS FILE IS FOR
  Builds tests/fixtures/sample_state.json: the hand-checked "golden" pipeline result for the
  Dancing Fish sample (5 sentences, 5 changes, 5 locators, 8 implied changes, 3 conflicts,
  5 questions, 12 brief rows, 7 Do-Not-Change groups). It goes through the Pydantic models, so the
  JSON always matches the contract. (JSON cannot hold comments, so this script documents it.)

  It lets the three of us work in parallel:
    * the graph, reconcile and assemble run on it before the parser / locator / ripple engine exist;
    * the API routes, exports and frontend render every screen from it before the graph exists;
    * the parser, locator and ripple engine must make their real output match it.

WHERE IT SITS IN THE WORKFLOW
  extract(sample PDF) + data/samples/email.txt -> build() -> sample_state.json
      -> tests/test_contract.py checks it against models.py and the real artwork
      -> graph.py / routes / frontend mock data use it as a stand-in
  Element IDs are looked up by CONTENT (not hard-coded "E030"), so it survives ID renumbering.
  Regenerate after changing models.py or the extractor:
      cd backend && ../.venv/bin/python -m tests.fixtures.build_sample_state

ON THE FRONTEND
  Until the real API is live, this is exactly what every screen shows: the five change cards, the
  three conflict cards, the five question cards, the twelve-row brief and the Do-Not-Change drawer.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from pathlib import Path

from app.config import SAMPLES_DIR
from app.models import BriefRow, Conflict, DoNotChange, EmailChange, ImpliedChange, Locator, Question, Sentence
from app.pipeline.extract import extract

OUT = Path(__file__).with_name("sample_state.json")


SUGAR_REASON = "Changing the sweetener changes sugar values; figures must come from the lab."


def build() -> dict[str, Any]:
    email = (SAMPLES_DIR / "email.txt").read_text()
    ex = extract(SAMPLES_DIR / "artwork.pdf")
    els = {e["id"]: e for e in ex["elements"]}

    def find(pred: Callable[[dict[str, Any]], bool]) -> str:
        return next(i for i, e in els.items() if e["kind"] != "dieline" and pred(e))

    # Resolve IDs by content, so the fixture survives ID renumbering.
    E_WEIGHT = find(lambda e: e["text"].strip() == "480g")
    E_TAG = find(lambda e: "tail fins" in e["text"])
    E_ING = find(lambda e: e["text"].startswith("INGREDIENTS"))
    E_ALG = find(lambda e: e["text"].startswith("ALLERGEN"))
    E_DIET = find(lambda e: e["text"].startswith("DIETARY"))
    E_SERV = find(lambda e: "servings per container" in e["text"])
    E_NUT = find(lambda e: "Total Sugars" in e["text"])
    E_BAR = find(lambda e: e["kind"] == "barcode")
    E_NAS1 = find(lambda e: e["text"].strip() == "NO ADDED")
    E_NAS2 = find(lambda e: e["text"].strip() == "SUGAR")
    E_SUG_ICON = find(lambda e: "Sugars 2.4g" in e["text"])          # back-panel nutrition icons
    E_PER100 = find(lambda e: "s u g a r s" in e["text"])            # letter-spaced per-100 g table
    E_VEG2 = find(lambda e: "suitable for vegetarians" in e["text"])
    ing = els[E_ING]["text"]

    # Sentence spans, numbered as in the spec (S2/S3 split at the colon). The real splitter lives in email_parser.py.
    spans = [
        "Hi team, we are moving Berry Crunch from 480 g to 600 g from the next production run.",
        "We are also simplifying the recipe:",
        "the oil is now sunflower oil only, and we are replacing the honey with date syrup.",
        'Please remove the line "Start tapping, swishing & shaking your tail fins!" as marketing is replacing it '
        "with new copy “Berry good mornings start with a splash of crunch”.",
        "The new barcode is coming from the GS1 team next week, so leave that empty for now.",
    ]
    sentences = []
    for i, t in enumerate(spans, 1):
        st = email.index(t)
        sentences.append(Sentence(id=f"S{i}", text=t, start=st, end=st + len(t)))

    changes = [
        EmailChange(id="C1", theme="weight", action="replace", target_description="Net weight",
                    old_value="480 g", new_value="600 g", source_sentence_ids=["S1"],
                    source_quote="we are moving Berry Crunch from 480 g to 600 g"),
        EmailChange(id="C2", theme="recipe", action="replace", target_description="Oil in ingredient list",
                    old_value=None, new_value="sunflower oil only", source_sentence_ids=["S3"],
                    source_quote="the oil is now sunflower oil only"),
        EmailChange(id="C3", theme="recipe", action="replace", target_description="Honey in ingredient list",
                    old_value="honey", new_value="date syrup", source_sentence_ids=["S3"],
                    source_quote="we are replacing the honey with date syrup"),
        EmailChange(id="C4", theme="copy", action="replace", target_description="Tagline",
                    old_value="Start tapping, swishing & shaking your tail fins!",
                    new_value="Berry good mornings start with a splash of crunch", source_sentence_ids=["S4"],
                    source_quote='Please remove the line "Start tapping, swishing & shaking your tail fins!"'),
        EmailChange(id="C5", theme="barcode", action="leave_empty", target_description="Barcode",
                    old_value=None, new_value=None, source_sentence_ids=["S5"],
                    source_quote="leave that empty for now"),
    ]
    for c in changes:
        assert c.source_quote in email, c.id

    oil_phrase = "Vegetable Oil (Rapeseed and Sunflower in varying proportions)"
    honey_phrase = "Honey (1%)"
    assert oil_phrase in ing and honey_phrase in ing

    locators = [
        Locator(change_id="C1", element_ids=[E_WEIGHT], matched_text={E_WEIGHT: "480g"}, match_method="exact", confidence=0.97),
        Locator(change_id="C2", element_ids=[E_ING], matched_text={E_ING: oil_phrase}, match_method="fuzzy", confidence=0.9),
        Locator(change_id="C3", element_ids=[E_ING], matched_text={E_ING: honey_phrase}, match_method="exact", confidence=0.97),
        Locator(change_id="C4", element_ids=[E_TAG], matched_text={E_TAG: els[E_TAG]["text"]}, match_method="exact", confidence=0.98),
        Locator(change_id="C5", element_ids=[E_BAR], matched_text={E_BAR: els[E_BAR]["text"]}, match_method="geometry", confidence=0.9),
    ]

    # Frozen from the verified ripple engine output (rules only), spec section 10.1.
    implied = [
        ImpliedChange(id="I1", rule_id="R-WEIGHT-02", trigger_change_id="C1", element="US net weight (oz / lb-oz) — add",
                      element_ids=[E_WEIGHT], current_value="480g", new_value="NET WT 21.16 OZ (1 LB 5.2 OZ) 600g",
                      reason="US labels declare net quantity in metric and US units; no ounce figure exists on the pack today.",
                      confidence=0.9),
        ImpliedChange(id="I2", rule_id="R-WEIGHT-03", trigger_change_id="C1", element="Servings per container",
                      element_ids=[E_SERV], current_value="8 servings per container",
                      new_value="about 7 servings per container",
                      reason="600 g ÷ 85 g serving = 7.06 servings.", confidence=0.9, needs_question="Q-SERVING"),
        ImpliedChange(id="I3", rule_id="R-ING-01", trigger_change_id="C3", element="Ingredient order and declared %",
                      element_ids=[E_ING], current_value=honey_phrase, new_value="Date Syrup (position and % to confirm)",
                      reason="Ingredients are listed by weight; date syrup's position and percentage must be confirmed.",
                      confidence=0.85, needs_question="Q-ING-POSITION"),
        ImpliedChange(id="I4", rule_id="R-ING-04", trigger_change_id="C3", element="Nutrition summary — sugars",
                      element_ids=[E_SUG_ICON], current_value="Sugars 2.4g", new_value="TBD — new values from lab",
                      reason=SUGAR_REASON, confidence=0.85, needs_question="Q-SUGARS"),
        ImpliedChange(id="I5", rule_id="R-ING-04", trigger_change_id="C3", element="Nutrition Facts — Total / Added Sugars",
                      element_ids=[E_NUT], current_value="Total Sugars 18g Incl. 0g Added Sugars",
                      new_value="TBD — new values from lab", reason=SUGAR_REASON, confidence=0.85, needs_question="Q-SUGARS"),
        ImpliedChange(id="I6", rule_id="R-ING-04", trigger_change_id="C3", element="Typical values per 100 g — sugars",
                      element_ids=[E_PER100], current_value="of w h i c h s u g a r s 1 5 g",
                      new_value="TBD — new values from lab", reason=SUGAR_REASON, confidence=0.85, needs_question="Q-SUGARS"),
        ImpliedChange(id="I7", rule_id="R-ING-06", trigger_change_id="C3", element="'NO ADDED SUGAR' claim",
                      element_ids=[E_NAS1, E_NAS2], current_value="NO ADDED SUGAR",
                      new_value="Review with regulatory — remove or reword",
                      reason="Date syrup is an added sugar, so the 'No added sugar' claim may not be permitted.",
                      confidence=0.75),
        ImpliedChange(id="I8", rule_id="R-WEIGHT-05", trigger_change_id="C1", element="Carton size / dieline",
                      element_ids=[], current_value="Carton sized for 480 g", new_value="Confirm with packaging team",
                      reason="A 25% larger fill may need a larger carton; if the dieline changes, every panel position "
                             "changes with it.", informational=True, confidence=0.8, needs_question="Q-CARTON"),
        ImpliedChange(id="I9", rule_id="R-ING-02", trigger_change_id="C2", element="Allergen statement",
                      element_ids=[E_ALG], current_value=els[E_ALG]["text"], new_value="No change expected — confirm",
                      reason="Sunflower oil and date syrup add no new major allergens; confirm with QA.",
                      informational=True, confidence=0.8),
        ImpliedChange(id="I10", rule_id="R-ING-07", trigger_change_id="C3", element="Dietary claim",
                      element_ids=[E_DIET, E_VEG2], current_value=els[E_DIET]["text"], new_value="No change — now consistent",
                      reason="Honey is not vegan; replacing it with date syrup makes the claim accurate.",
                      informational=True, confidence=0.7),
    ]
    imp = {i.id: i for i in implied}

    conflicts = [
        Conflict(id="K1", change_id="C3", kind="sheet_vs_artwork",
                 description="Honey percentage differs: content sheet says 9%, artwork says 1%.",
                 evidence={"artwork": honey_phrase, "sheet": "Honey (9%)", "sheet_cell": "Content Sheet - US!B26"},
                 element_ids=[E_ING], options=["Trust artwork (1%)", "Trust content sheet (9%)"],
                 default_option="Trust artwork (1%)", blocking=False),
        Conflict(id="K2", change_id="C4", kind="text_fidelity",
                 description="Email uses straight quotes around the old line and curly quotes around the new copy.",
                 evidence={"email": "“Berry good mornings start with a splash of crunch”"}, element_ids=[E_TAG],
                 options=["Use the exact characters from the email", "Use plain text without quotes"],
                 default_option="Use plain text without quotes", blocking=False),
        Conflict(id="K3", change_id="C3", kind="claim_conflict",
                 description="Artwork claims 'NO ADDED SUGAR' but the recipe has honey, coconut sugar and will have date syrup.",
                 evidence={"artwork": "NO ADDED SUGAR", "ingredients": "Honey (1%), Coconut Sugar"},
                 element_ids=[E_NAS1, E_NAS2], options=["Flag for regulatory review", "Remove the claim", "Keep the claim"],
                 default_option="Flag for regulatory review", blocking=True),
    ]

    # Question ids are the rule pack's question keys (ripple_rules.yaml `question:`), so an
    # ImpliedChange.needs_question points straight at its question.
    questions = [
        Question(id="Q-SERVING", prompt="The serving size reads '85' with no unit. Is it 85 g, and should servings be rounded?",
                 why_we_ask="Needed to recalculate servings per container (R-WEIGHT-03).", rule_id="R-WEIGHT-03",
                 options=["85 g, round to 'about 7'", "Different serving size"], default="85 g, round to 'about 7'",
                 blocks_rows=["I2"]),
        Question(id="Q-SUGARS", prompt="Will Total and Added Sugars change with date syrup?",
                 why_we_ask="Nutrition values must come from the lab (R-ING-04).", rule_id="R-ING-04",
                 options=["To be supplied by lab (TBD)", "I have the new values"], default="To be supplied by lab (TBD)",
                 blocks_rows=["I4", "I5", "I6"]),
        Question(id="Q-ING-POSITION", prompt="Does date syrup keep honey's position and declared percentage in the ingredient list?",
                 why_we_ask="Ingredients are ordered by weight (R-ING-01).", rule_id="R-ING-01",
                 options=["Keep position, % to be confirmed", "Different position"],
                 default="Keep position, % to be confirmed", blocks_rows=["I3"]),
        Question(id="Q-BARCODE", prompt="Should the barcode area be blank or show a 'barcode pending' marker on proofs?",
                 why_we_ask="The new code arrives next week (R-BAR-01).", rule_id="R-BAR-01",
                 options=["Blank, no placeholder", "Show 'barcode pending' marker"], default="Blank, no placeholder",
                 blocks_rows=["R7"]),
        Question(id="Q-CARTON", prompt="Does the physical carton size change for the 600 g fill?",
                 why_we_ask="A larger carton changes the dieline (R-WEIGHT-05).", rule_id="R-WEIGHT-05",
                 options=["Not known, flag to packaging team", "Same carton", "New carton"],
                 default="Not known, flag to packaging team", blocks_rows=["I8"]),
    ]

    def loc(eid: str) -> str:
        e = els[eid]
        from app.pipeline.extract import panel_label
        return f"{panel_label(e['panel'])}, page {e['page']}"

    def implied_row(rid: str, iid: str, theme: str, source: str, flags: list[str] | None = None) -> BriefRow:
        i = imp[iid]
        return BriefRow(id=rid, origin="implied", theme=theme, element=i.element, current_value=i.current_value,
                        new_value=i.new_value, location=loc(i.element_ids[0]) if i.element_ids else
                        "Whole carton (outside artwork scope)", element_ids=i.element_ids, reason=i.reason,
                        source=source, rule_id=i.rule_id, confidence=i.confidence,
                        flags=(flags or []) + (["informational"] if i.informational else []))

    rows = [
        BriefRow(id="R1", origin="requested", theme="weight", element="Net weight statement", current_value="480g",
                 new_value="600g", location=loc(E_WEIGHT), element_ids=[E_WEIGHT],
                 reason="Pack size increases from 480 g to 600 g.", source="Email S1: “from 480 g to 600 g”",
                 match_method="exact", confidence=0.97),
        BriefRow(id="R2", origin="implied", theme="weight", element="US net weight (oz / lb-oz) — add",
                 current_value="(none on pack)", new_value=imp["I1"].new_value, location=loc(E_WEIGHT),
                 element_ids=[E_WEIGHT], reason=imp["I1"].reason, source="Rule R-WEIGHT-02 (computed from 600 g)",
                 rule_id="R-WEIGHT-02", confidence=0.9),
        implied_row("R3", "I2", "weight", "Rule R-WEIGHT-03 + answer to Q-SERVING", ["default_applied"]),
        BriefRow(id="R4", origin="requested", theme="recipe", element="Ingredients — oil", current_value=oil_phrase,
                 new_value="Sunflower Oil", location=loc(E_ING), element_ids=[E_ING],
                 reason="Recipe now uses sunflower oil only.", source="Email S3: “the oil is now sunflower oil only”",
                 match_method="fuzzy", confidence=0.9),
        BriefRow(id="R5", origin="requested", theme="recipe", element="Ingredients — honey", current_value=honey_phrase,
                 new_value="Date Syrup (1%)", location=loc(E_ING), element_ids=[E_ING],
                 reason="Honey is replaced by date syrup.", source="Email S3: “replacing the honey with date syrup”",
                 match_method="exact", confidence=0.95, flags=["percentage_to_confirm"]),
        BriefRow(id="R6", origin="requested", theme="copy", element="Tagline", current_value=els[E_TAG]["text"],
                 new_value="Berry good mornings start with a splash of crunch", location=loc(E_TAG), element_ids=[E_TAG],
                 reason="Marketing is replacing the tagline.", source="Email S4", match_method="exact", confidence=0.98),
        BriefRow(id="R7", origin="requested", theme="barcode", element="Barcode graphic and digits",
                 current_value="Current barcode", new_value="LEAVE EMPTY — keep space and quiet zone, no placeholder",
                 location=loc(E_BAR), element_ids=[E_BAR],
                 reason="New barcode arrives from GS1 next week.", source="Email S5: “leave that empty for now”",
                 match_method="geometry", confidence=0.9),
        implied_row("R8", "I3", "recipe", "Rule R-ING-01"),
        implied_row("R9", "I5", "recipe", "Rule R-ING-04 + answer to Q-SUGARS", ["default_applied"]),
        implied_row("R10", "I4", "recipe", "Rule R-ING-04 + answer to Q-SUGARS", ["default_applied"]),
        implied_row("R11", "I6", "recipe", "Rule R-ING-04 + answer to Q-SUGARS", ["default_applied"]),
        implied_row("R12", "I7", "recipe", "Rule R-ING-06 / conflict K3"),
        implied_row("R13", "I9", "recipe", "Rule R-ING-02"),
        implied_row("R14", "I10", "recipe", "Rule R-ING-07"),
        implied_row("R15", "I8", "weight", "Rule R-WEIGHT-05 + answer to Q-CARTON"),
    ]

    used = {i for r in rows for i in r.element_ids}
    def ids_where(pred: Callable[[dict[str, Any]], bool]) -> list[str]:  # each element lands in exactly one group (first match wins)
        got = [i for i, e in els.items() if i not in used and e["kind"] != "dieline" and pred(e)]
        used.update(got)
        return got
    dnc = [
        DoNotChange(group="Brand identity", element_ids=ids_where(lambda e: "DANCING FISH" in e["text"].upper() or
                                                                   e["text"] in ("GRANOLA", "GRANOLA GRANOLA")),
                    note="Logo, brand name and wordmarks stay as they are."),
        DoNotChange(group="Product identity", element_ids=ids_where(lambda e: e["text"] in ("BERRY CRUNCH", "PACKED WITH GOODNESS")
                                                                     or e["kind"] == "image"),
                    note="Product name, flavour and photography unchanged."),
        DoNotChange(group="Nutrition Facts (other values)", element_ids=ids_where(lambda e: e["panel"] == "left" and e["kind"] == "text"),
                    note="Only the rows listed in the brief change in the nutrition panel."),
        DoNotChange(group="Claims and certifications", element_ids=ids_where(
            lambda e: e["text"] in ("OVEN BAKED", "GMO", "FREE") or e["text"].startswith("All our products")),
                    note="Other claims unchanged (USDA Organic, Certified Vegan and recycling marks are vector logos)."),
        DoNotChange(group="Back-of-pack info", element_ids=ids_where(lambda e: e["panel"] == "back" and e["kind"] == "text"
                                                                     and len(e["text"]) > 3),
                    note="Storage, producer line and front-of-pack mini nutrition icons unchanged."),
        DoNotChange(group="Dieline and print marks", element_ids=[i for i, e in els.items() if e["kind"] == "dieline"],
                    note="Fold lines, orientation and plate marks are production marks, not artwork."),
        DoNotChange(group="Barcode quiet zone", element_ids=[E_BAR], note="Keep barcode space and size unchanged."),
    ]
    for d in dnc:
        d.items = [els[i]["text"][:60] for i in d.element_ids]

    return {
        "session_id": "sample",
        "email_text": email,
        "sentences": [s.model_dump() for s in sentences],
        "changes": [c.model_dump() for c in changes],
        "locators": [l.model_dump() for l in locators],
        "implied": [i.model_dump() for i in implied],
        "conflicts": [c.model_dump() for c in conflicts],
        "questions": [q.model_dump() for q in questions],
        "answers": {},
        "rows": [r.model_dump() for r in rows],
        "do_not_change": [d.model_dump() for d in dnc],
        "status": "in_review",
        "pdf_hash": ex["hash"],
    }


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), ensure_ascii=False, indent=1))
    print(f"wrote {OUT}")
