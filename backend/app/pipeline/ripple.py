"""
WHAT THIS FILE IS FOR
  The Ripple Engine: finds every change the email did NOT mention but that follows from it.
  Part 1 (deterministic): for each requested change, the rules in knowledge/ripple_rules.yaml whose
    trigger matches are run. Each rule's `handler` (a function below) searches the artwork with
    the rule's generic patterns and builds ImpliedChange rows. All numbers come from units.py.
  Part 2 (AI): one LLM call proposes further affected elements. A proposal survives only if it cites
    a real element id that no row covers yet, and quotes that element verbatim. It is capped at
    confidence 0.7 and badged "AI-suggested" so a human must confirm it.
  Rows are ordered actionable-first (rule order), informational rows last, and numbered I1..In.

WHERE IT SITS IN THE WORKFLOW
  graph node `ripple`:
    changes  (email_parser.py)  ─┐
    locators (locator.py)       ─┼─> ripple() -> state.implied (I1..In)
    elements (extract.py)       ─┘       │
    answers  (user, from conflicts.py questions) — e.g. a corrected serving size
                                         ├─> conflicts.py: rows with needs_question -> questions to ask;
                                         │   matching_rules() tells it which rule questions apply
                                         └─> assemble.py -> six-column brief rows -> verify.py
  Uses llm/gateway.complete_json(prompts.IMPLICATION_PROPOSER); if no model is available the rules
  still run and only the AI suggestions are skipped.

ON THE FRONTEND
  Every blue "Implied (rule)" row and purple "AI-suggested" row in Step 3 "Review", e.g.
    "US net weight (oz / lb-oz) — add · NET WT 21.16 OZ (1 LB 5.2 OZ) 600g · Rule R-WEIGHT-02"
    "Servings per container · 8 → about 7 servings per container · Rule R-WEIGHT-03"
  Informational rows ("Allergen statement — no change expected, confirm") show in grey.

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, Field

from .. import config
from ..knowledge import units
from ..knowledge.rules import Rule, RulePack, load_rules
from ..llm import gateway
from ..llm.prompts import IMPLICATION_PROPOSER
from ..models import ArtworkElement, EmailChange, ImpliedChange, Locator
from .extract import normalize

log = logging.getLogger("briefforge.ripple")

AI_CONFIDENCE_CAP = 0.7      # spec: AI suggestions never exceed this; never pre-accepted
# Marks an implied change that ADDS something not printed today (assemble.py shows "(none on pack)").
ADD_SUFFIX = " — add"


# ---------------------------------------------------------------- text search helpers
@dataclass(frozen=True)
class Hit:
    """One place a pattern matched: the element(s) and the exact printed text that matched."""
    element_ids: tuple[str, ...]
    text: str          # exact characters from the artwork (substring of the joined element texts)


def _squash_map(text: str) -> tuple[str, list[int]]:
    """Lowercase alphanumerics (and %) only, with a map back to original positions.
    Lets 'of w h i c h s u g a r s 1 5 g' (letter-spaced print) match 'ofwhichsugars15g'."""
    chars: list[str] = []
    idx: list[int] = []
    for i, ch in enumerate(text.lower()):
        if ch.isalnum() or ch == "%":
            chars.append(ch)
            idx.append(i)
    return "".join(chars), idx


def find_spaced(pattern: str, text: str) -> str | None:
    """Search `pattern` (written against squashed text) and return the EXACT original slice."""
    sq, idx = _squash_map(text)
    m = re.search(pattern, sq)
    if not m or m.end() == m.start():
        return None
    return text[idx[m.start()]:idx[m.end() - 1] + 1]


def find_phrase(phrase: str, text: str) -> tuple[int, int] | None:
    """Case/space/quote-insensitive search for a phrase; returns the span in the ORIGINAL text."""
    if not phrase.strip():
        return None
    words = [re.escape(w) for w in normalize(phrase).split()]
    m = re.search(r"\b" + r"\W+".join(words) + r"\b", text, re.I)
    return (m.start(), m.end()) if m else None


def _neighbour_groups(elements: list[ArtworkElement]) -> list[list[ArtworkElement]]:
    """Text split across stacked elements (e.g. a round badge 'NO ADDED' / 'SUGAR') is searched as
    one string: each element plus up to two close neighbours of the same type size on the same panel."""
    groups: list[list[ArtworkElement]] = []
    for e in elements:
        near = [o for o in elements if o.id != e.id and o.panel == e.panel and abs(o.font_size - e.font_size) <= 0.5
                and abs(o.bbox.cx - e.bbox.cx) <= 3 * max(e.font_size, 1)
                and 0 < o.bbox.cy - e.bbox.cy <= 3 * max(e.font_size, 1)]
        near.sort(key=lambda o: o.bbox.cy)
        if near:
            groups.append([e] + near[:2])
    return groups


def search(patterns: list[str], elements: list[ArtworkElement], exclude: set[str] | None = None) -> list[Hit]:
    """Every element (or stacked group) whose normalised text matches any pattern. Single elements
    first; groups only for matches no single element explains."""
    exclude = exclude or set()
    pool = [e for e in elements if e.kind == "text" and e.id not in exclude]
    hits: list[Hit] = []
    covered: set[str] = set()
    for e in pool:
        for p in patterns:
            m = re.search(p, e.search_text)
            if m:
                span = find_phrase(m.group(0), e.text)
                hits.append(Hit((e.id,), e.text[span[0]:span[1]] if span else e.text))
                covered.add(e.id)
                break
    for g in _neighbour_groups(pool):
        if any(x.id in covered for x in g):
            continue
        joined = " ".join(x.text for x in g)
        for p in patterns:
            m = re.search(p, normalize(joined))
            if m:
                span = find_phrase(m.group(0), joined)
                used = tuple(x.id for x in g)
                hits.append(Hit(used, joined[span[0]:span[1]] if span else joined))
                covered.update(used)
                break
    return hits


def _title_like(sample: str, value: str) -> str:
    """Mirror the artwork's capitalisation: 'Honey (1%)' style -> 'Date Syrup'."""
    if sample[:1].isupper() and not sample.isupper():
        return " ".join(w[:1].upper() + w[1:] for w in value.split())
    if sample.isupper():
        return value.upper()
    return value


# ---------------------------------------------------------------- context handed to handlers
@dataclass
class Ctx:
    change: EmailChange
    rule: Rule
    pack: RulePack
    elements: list[ArtworkElement]
    by_id: dict[str, ArtworkElement]
    locators: dict[str, Locator]       # change_id -> locator
    changes: list[EmailChange]
    answers: dict[str, str]

    @property
    def located_ids(self) -> list[str]:
        loc = self.locators.get(self.change.id)
        return list(loc.element_ids) if loc else []

    @property
    def all_located(self) -> set[str]:
        return {i for loc in self.locators.values() for i in loc.element_ids}

    def row(self, element: str, element_ids: list[str], current: str, new: str, reason: str | None = None,
            informational: bool = False, confidence: float | None = None,
            needs_question: str | None = None) -> ImpliedChange:
        return ImpliedChange(
            id="", rule_id=self.rule.id, trigger_change_id=self.change.id, element=element,
            element_ids=element_ids, current_value=current, new_value=new,
            reason=reason or self.rule.reason, informational=informational,
            confidence=self.rule.confidence if confidence is None else confidence,
            needs_question=needs_question)


Handler = Callable[[Ctx], list[ImpliedChange]]
HANDLERS: dict[str, Handler] = {}


def handler(name: str) -> Callable[[Handler], Handler]:
    """Register a function under the `handler:` name used in ripple_rules.yaml."""
    def wrap(fn: Handler) -> Handler:
        HANDLERS[name] = fn
        return fn
    return wrap


# ---------------------------------------------------------------- weight rules
def _weights(ctx: Ctx) -> tuple[float | None, float | None, str]:
    """(old grams, new grams, how the old weight is printed on the pack e.g. '480g')."""
    old_ws = units.parse_weights(ctx.change.old_value or "")
    new_ws = units.parse_weights(ctx.change.new_value or "")
    printed = ""
    for eid in ctx.located_ids:
        ws = units.parse_weights(ctx.by_id[eid].text)
        if ws:
            printed = ws[0].raw
            old_ws = old_ws or ws
            break
    old_g = old_ws[0].grams if old_ws else None
    new_g = new_ws[0].grams if new_ws else None
    return old_g, new_g, printed or (ctx.change.old_value or "")


@handler("weight_metric_all")
def weight_metric_all(ctx: Ctx) -> list[ImpliedChange]:
    """Other places the OLD weight is printed that the locator did not already cover."""
    old_g, new_g, _ = _weights(ctx)
    if old_g is None or new_g is None:
        return []
    out: list[ImpliedChange] = []
    for e in ctx.elements:
        if e.kind != "text" or e.id in ctx.all_located:
            continue
        for w in units.parse_weights(e.text):
            if abs(w.grams - old_g) < 0.5 and w.unit in ("g", "kg", "gr", "gram", "grams"):
                out.append(ctx.row("Net weight (additional occurrence)", [e.id], w.raw,
                                   units.format_grams(new_g, like=w.raw)))
                break
    return out


# A printed US net-weight statement: optional "NET WT", the ounces, optional "(1 LB 0.9 OZ)".
_OZ_STATEMENT_RE = re.compile(
    r"(?P<prefix>net\s*w(?:eigh)?t\.?\s*:?\s*)?\d+(?:\.\d+)?\s*oz\.?"
    r"(?P<lboz>\s*\(\s*\d+\s*lbs?\.?\s*\d+(?:\.\d+)?\s*oz\.?\s*\))?", re.I)


@handler("weight_us_customary")
def weight_us_customary(ctx: Ctx) -> list[ImpliedChange]:
    """Recompute an existing oz / lb-oz figure, or ADD the US declaration when none exists."""
    _, new_g, printed = _weights(ctx)
    if new_g is None:
        return []
    oz = units.oz_string(new_g).upper()
    lbo = units.lb_oz_string(new_g)
    statement = f"NET WT {oz}{f' ({lbo.upper()})' if lbo else ''} {units.format_grams(new_g, like=printed or None)}"
    out: list[ImpliedChange] = []
    for e in ctx.elements:
        if e.kind != "text":
            continue
        m = _OZ_STATEMENT_RE.search(e.text)
        if not m:
            continue
        # Replace the whole printed statement and mirror its shape: keep "NET WT" and the
        # "(1 LB 0.9 OZ)" part only if the artwork has them; the metric part is R-WEIGHT-01's job.
        current = m.group(0).strip()
        new = (("NET WT " if m.group("prefix") else "") + oz
               + (f" ({lbo.upper()})" if m.group("lboz") and lbo else ""))
        if current.islower():
            new = new.lower()
        out.append(ctx.row("Net weight (oz / lb-oz)", [e.id], current, new,
                           reason=f"{ctx.rule.reason} {units.format_grams(new_g)} = {units.oz_string(new_g)}"
                                  f"{f' = {lbo}' if lbo else ''}."))
    if out:
        return out
    anchor = ctx.located_ids[:1]
    return [ctx.row(f"US net weight (oz / lb-oz){ADD_SUFFIX}", anchor, printed or "(none on pack)", statement,
                    reason="US labels declare net quantity in metric and US units; no ounce figure exists "
                           "on the pack today.")]


_SERVING_SIZE_RE = re.compile(r"serving\s+size\s*:?\s*(\d+(?:\.\d+)?)\s*(g|ml)?\b", re.I)


@handler("weight_servings")
def weight_servings(ctx: Ctx) -> list[ImpliedChange]:
    """Servings per container = new net weight / serving size, with label rounding (units.py)."""
    _, new_g, _ = _weights(ctx)
    if new_g is None:
        return []
    out: list[ImpliedChange] = []
    for h in search(ctx.rule.targets, ctx.elements):
        el = ctx.by_id[h.element_ids[0]]
        m_line = re.search(r"(?:about\s+)?\d+(?:\.\d+)?\s+servings?\s+per\s+(?:container|pack|package)", el.text, re.I)
        current = m_line.group(0) if m_line else h.text
        size = _SERVING_SIZE_RE.search(el.text) or next(
            (m for m in (_SERVING_SIZE_RE.search(e.text) for e in ctx.elements if e.panel == el.panel) if m), None)
        answered = _number(ctx.answers.get(ctx.rule.question or ""))
        serving_g = answered or (float(size.group(1)) if size else None)
        if serving_g is None:
            out.append(ctx.row("Servings per container", [el.id], current, "TBD — serving size needed",
                               reason="Servings must be recalculated for the new weight, but the serving size "
                                      "could not be read.", confidence=0.6, needs_question=ctx.rule.question))
            continue
        unit_known = bool(answered) or bool(size and size.group(2))
        raw = units.servings(new_g, serving_g)
        new_line = units.servings_string(new_g, serving_g, like=current)
        out.append(ctx.row(
            "Servings per container", [el.id], current, new_line,
            reason=f"{units.format_grams(new_g)} ÷ {serving_g:g} g serving = {raw:.2f} servings.",
            needs_question=None if unit_known else ctx.rule.question))
    return out


def _number(text: str | None) -> float | None:
    m = re.search(r"\d+(?:\.\d+)?", text or "")
    return float(m.group(0)) if m else None


@handler("flag_elements")
def flag_elements(ctx: Ctx) -> list[ImpliedChange]:
    """Size / value claims that may no longer be true after a weight change."""
    return [ctx.row("Size claim", list(h.element_ids), h.text, "Review claim against the new weight")
            for h in search(ctx.rule.targets, ctx.elements)]


@handler("informational_carton")
def informational_carton(ctx: Ctx) -> list[ImpliedChange]:
    old_g, new_g, _ = _weights(ctx)
    direction = ctx.rule.trigger.get("direction")
    if old_g is None or new_g is None or (direction == "increase" and new_g <= old_g):
        return []
    pct = (new_g - old_g) / old_g * 100
    return [ctx.row("Carton size / dieline", [], f"Carton sized for {units.format_grams(old_g)}",
                    "Confirm with packaging team",
                    reason=f"A {pct:.0f}% larger fill may need a larger carton; if the dieline changes, "
                           "every panel position changes with it.",
                    informational=True, needs_question=ctx.rule.question)]


# ---------------------------------------------------------------- ingredient rules
def _ingredient_block(ctx: Ctx) -> ArtworkElement | None:
    hits = search(["^ingredients?\\s*:"], ctx.elements)
    return ctx.by_id[hits[0].element_ids[0]] if hits else None


def _recipe_changes(ctx: Ctx) -> list[EmailChange]:
    return [c for c in ctx.changes if c.theme == "recipe"]


def _new_ingredients(ctx: Ctx) -> list[str]:
    out: list[str] = []
    for c in _recipe_changes(ctx):
        if c.new_value:
            out.append(re.sub(r"\s+only$", "", c.new_value.strip(), flags=re.I))
    return out


@handler("ingredient_order")
def ingredient_order(ctx: Ctx) -> list[ImpliedChange]:
    """A different ingredient replaces (or removes) one: its position by weight and declared % must be confirmed."""
    c = ctx.change
    old, new = (c.old_value or "").strip(), (c.new_value or "").strip()
    if not old or (c.action == "replace" and (not new or normalize(old) in normalize(new))):
        return []                                    # e.g. "oil is now sunflower oil only" narrows, not replaces
    block = _ingredient_block(ctx)
    if block is None:
        return []
    span = find_phrase(old, block.text)
    if span is None:
        return []
    tail = re.match(r"\s*\(\s*\d+(?:\.\d+)?\s*%\s*\)", block.text[span[1]:])   # declared percentage, e.g. "(1%)"
    end = span[1] + (tail.end() if tail else 0)
    current = block.text[span[0]:end]
    if c.action == "remove":
        new_text = "Remove; confirm the order of the remaining ingredients"
    else:
        new_text = f"{_title_like(current, new)} (position{' and %' if tail else ''} to confirm)"
    return [ctx.row("Ingredient order and declared %", [block.id], current, new_text,
                    reason=f"Ingredients are listed by weight; {new or 'the change'}'s position"
                           f"{' and percentage' if tail else ''} must be confirmed.",
                    needs_question=ctx.rule.question)]


@handler("allergen_check")
def allergen_check(ctx: Ctx) -> list[ImpliedChange]:
    hits = search(ctx.rule.targets, ctx.elements)
    hits = [h for h in hits if re.search(r"allergen|contains|may contain", normalize(ctx.by_id[h.element_ids[0]].text))
            and not re.search(r"servings?\s+per", normalize(ctx.by_id[h.element_ids[0]].text))]
    if not hits:
        return []
    added = _new_ingredients(ctx)
    risky = [i for i in added if "allergen" in ctx.pack.classes_of(i)]
    ids = [i for h in hits for i in h.element_ids]
    first = ctx.by_id[ids[0]].text
    if risky:
        return [ctx.row("Allergen statement", ids, first, f"Update for {', '.join(risky)}",
                        reason=f"{', '.join(risky).capitalize()} is a major allergen; the statement must declare it.",
                        confidence=0.9)]
    names = " and ".join(added) if added else "The new ingredients"
    return [ctx.row("Allergen statement", ids, first, "No change expected — confirm",
                    reason=f"{names[:1].upper() + names[1:]} add no new major allergens; confirm with QA.",
                    informational=True)]


@handler("removed_ingredient_mentions")
def removed_ingredient_mentions(ctx: Ctx) -> list[ImpliedChange]:
    """Claims, badges or copy still naming an ingredient that leaves the recipe."""
    old = (ctx.change.old_value or "").strip()
    if not old:
        return []
    block = _ingredient_block(ctx)
    skip = set(ctx.all_located) | ({block.id} if block else set())
    pattern = r"\b" + r"\W+".join(re.escape(w) for w in normalize(old).split()) + r"\b"
    return [ctx.row(f"Mention of {old}", list(h.element_ids), h.text, "Remove or revise",
                    reason=f"The pack still mentions {old}, which is being removed from the recipe.")
            for h in search([pattern], ctx.elements, exclude=skip)
            if not re.search(r"allergen|contains", normalize(ctx.by_id[h.element_ids[0]].text))]


# Sugar figures, written against squashed text: "Total Sugars 18g Incl. 0g Added Sugars",
# "Sugars 2.4g", "of w h i c h s u g a r s 1 5 g".
_SUGAR_RE = r"(?:total)?(?:ofwhich)?sugars?\d+(?:\d)*g(?:incl\d+g?addedsugars)?"


@handler("nutrition_tbd")
def nutrition_tbd(ctx: Ctx) -> list[ImpliedChange]:
    """Every printed sugar value must be re-measured by the lab (never estimated)."""
    out: list[ImpliedChange] = []
    for e in ctx.elements:
        if e.kind != "text":
            continue
        found = find_spaced(_SUGAR_RE, e.text)
        if not found:
            continue
        sq = _squash_map(found)[0]
        name = ("Nutrition Facts — Total / Added Sugars" if sq.startswith("total")
                else "Typical values per 100 g — sugars" if sq.startswith("ofwhich")
                else "Nutrition summary — sugars")
        out.append(ctx.row(name, [e.id], found, "TBD — new values from lab",
                           reason="Changing the sweetener changes sugar values; figures must come from the lab.",
                           needs_question=ctx.rule.question))
    return out


@handler("oil_single")
def oil_single(ctx: Ctx) -> list[ImpliedChange]:
    """Other oil declarations (outside the located one) that still list alternatives."""
    skip = set(ctx.all_located)
    hits = search([r"\boils?\b.*\b(?:and/or|or|varying proportions)\b"], ctx.elements, exclude=skip)
    single = _new_ingredients(ctx)[0] if _new_ingredients(ctx) else "the single oil"
    return [ctx.row("Oil declaration (other occurrence)", list(h.element_ids), h.text,
                    f"{_title_like(h.text, single)}") for h in hits]


@handler("claim_conflict")
def claim_conflict(ctx: Ctx) -> list[ImpliedChange]:
    new = ctx.change.new_value or "the new sweetener"
    return [ctx.row(f"'{h.text}' claim", list(h.element_ids), h.text, "Review with regulatory — remove or reword",
                    reason=f"{new[:1].upper() + new[1:]} is an added sugar, so the '{h.text.capitalize()}' claim "
                           "may not be permitted.")
            for h in search(ctx.rule.targets, ctx.elements)]


@handler("dietary_claim")
def dietary_claim(ctx: Ctx) -> list[ImpliedChange]:
    """Vegan / vegetarian / free-from claims re-checked against the ingredient swap."""
    c = ctx.change
    old_cls = ctx.pack.classes_of(c.old_value)
    new_cls = ctx.pack.classes_of(c.new_value)
    hits = search(ctx.rule.targets, ctx.elements)
    if not hits:
        return []
    ids = [i for h in hits for i in h.element_ids]
    first = ctx.by_id[ids[0]].text
    if "animal" in new_cls:
        return [ctx.row("Dietary claim", ids, first, "Remove or revise the claim", confidence=0.85,
                        reason=f"{c.new_value} is animal-derived, so the dietary claim may no longer hold.")]
    if "animal" in old_cls:
        return [ctx.row("Dietary claim", ids, first, "No change — now consistent", informational=True,
                        reason=f"{(c.old_value or '').capitalize()} is not vegan; replacing it with {c.new_value} "
                               "makes the claim accurate.")]
    return []


# ---------------------------------------------------------------- copy + barcode rules
@handler("copy_other_occurrences")
def copy_other_occurrences(ctx: Ctx) -> list[ImpliedChange]:
    old = ctx.change.old_value or ""
    if not old or not ctx.change.new_value:
        return []
    skip = set(ctx.all_located)
    out: list[ImpliedChange] = []
    for e in ctx.elements:
        if e.kind == "text" and e.id not in skip:
            span = find_phrase(old, e.text)
            if span:
                out.append(ctx.row("Copy (additional occurrence)", [e.id], e.text[span[0]:span[1]], ctx.change.new_value))
    return out


@handler("copy_length")
def copy_length(ctx: Ctx) -> list[ImpliedChange]:
    old, new = ctx.change.old_value or "", ctx.change.new_value or ""
    longer = units.pct_longer(old, new)
    if not old or not new or longer <= (ctx.rule.threshold or 0.15):
        return []
    return [ctx.row("Copy length / fit", ctx.located_ids, old, "Check fit at current type size",
                    reason=f"The new copy is {longer:.0%} longer than the old; it may not fit the same space.",
                    informational=True)]


@handler("barcode_empty")
def barcode_empty(ctx: Ctx) -> list[ImpliedChange]:
    """The requested row already says LEAVE EMPTY; this rule only contributes its question
    (proof marker or blank), which conflicts.py asks via matching_rules()."""
    return []


# ---------------------------------------------------------------- rule matching
def matching_rules(change: EmailChange, pack: RulePack | None = None) -> list[Rule]:
    """Rules whose trigger matches a change. Public so conflicts.py can ask a rule's question even
    when the rule produced no row (e.g. R-BAR-01)."""
    pack = pack or load_rules()
    out: list[Rule] = []
    blob = " ".join(x for x in (change.old_value, change.new_value, change.target_description) if x)
    for r in pack.rules:
        t = r.trigger
        if t.get("theme") and t["theme"] != change.theme:
            continue
        actions = t.get("action")
        if actions and change.action not in (actions if isinstance(actions, list) else [actions]):
            continue
        cls = t.get("ingredient_class")
        if cls and cls not in pack.classes_of(blob):
            continue
        out.append(r)
    return out


# ---------------------------------------------------------------- LLM proposals
class _Proposal(BaseModel):
    element_id: str
    why: str = ""
    proposed_new_value: str | None = None
    evidence: str = ""


class _ProposalReply(BaseModel):
    proposals: list[_Proposal] = Field(default_factory=list)


def _propose(changes: list[EmailChange], elements: list[ArtworkElement], covered: set[str]) -> list[ImpliedChange]:
    by_id = {e.id: e for e in elements}
    texts = [e for e in elements if e.kind == "text"]
    requested = "\n".join(f"{c.id} [{c.theme}/{c.action}] {c.target_description}: "
                          f"{c.old_value or '-'} -> {c.new_value or '-'}" for c in changes)
    carton = "\n".join(f"{e.id} ({e.panel}): {e.text}" for e in texts)
    user = (f"REQUESTED CHANGES:\n{requested}\n\nCARTON TEXT (id (panel): text):\n{carton}\n\n"
            f"ALREADY COVERED IDS: {', '.join(sorted(covered)) or 'none'}")
    reply = gateway.complete_json(IMPLICATION_PROPOSER, user, model=config.REASONING_MODEL, schema=_ProposalReply)
    numbers_known = {n for c in changes for n in re.findall(r"\d+(?:\.\d+)?", f"{c.old_value} {c.new_value}")}
    out: list[ImpliedChange] = []
    for p in reply.proposals:
        el = by_id.get(p.element_id)
        if el is None or el.kind != "text" or p.element_id in covered:
            log.info("dropping AI proposal for unknown/covered/non-text id %s", p.element_id)
            continue                                         # closed-world ID rule
        span = find_phrase(p.evidence, el.text) if p.evidence else None
        if span is None:
            log.info("dropping AI proposal for %s: evidence not verbatim", p.element_id)
            continue                                         # evidence must be the element's own words
        new = (p.proposed_new_value or "").strip() or "Review — see reason"
        confidence = AI_CONFIDENCE_CAP
        invented = set(re.findall(r"\d+(?:\.\d+)?", new)) - numbers_known - set(re.findall(r"\d+(?:\.\d+)?", el.text))
        if invented:                                         # LLM must not do arithmetic
            new, confidence = "Recompute — see reason", 0.5
        out.append(ImpliedChange(id="", rule_id="LLM", trigger_change_id=None, element=el.text[:60],
                                 element_ids=[el.id], current_value=el.text[span[0]:span[1]], new_value=new,
                                 reason=p.why.strip() or "Suggested by AI review.", origin="ai_suggested",
                                 confidence=confidence))
        covered.add(el.id)
    return out


# ---------------------------------------------------------------- public API
def ripple(changes: list[EmailChange], locators: list[Locator], elements: list[ArtworkElement],
           answers: dict[str, str] | None = None, use_llm: bool = True) -> list[ImpliedChange]:
    """All implied changes for the requested changes: rule rows first, then AI suggestions."""
    pack = load_rules()
    rule_order = {r.id: i for i, r in enumerate(pack.rules)}
    by_id = {e.id: e for e in elements}
    loc_by_change = {l.change_id: l for l in locators}
    rows: list[ImpliedChange] = []
    seen: set[tuple[str, tuple[str, ...], str]] = set()

    for change in changes:
        for rule in matching_rules(change, pack):
            fn = HANDLERS.get(rule.handler)
            if fn is None:
                log.error("rule %s names unknown handler %s", rule.id, rule.handler)
                continue
            ctx = Ctx(change, rule, pack, elements, by_id, loc_by_change, changes, answers or {})
            for r in fn(ctx):
                key = (r.rule_id, tuple(r.element_ids), r.current_value)   # one row per rule+place
                if key in seen:
                    continue
                seen.add(key)
                rows.append(r)

    # Actionable rows first, informational last; within each, rule-pack order; stable otherwise.
    rows.sort(key=lambda r: (r.informational, rule_order.get(r.rule_id, 999)))

    if use_llm:
        covered = {i for l in locators for i in l.element_ids} | {i for r in rows for i in r.element_ids}
        try:
            rows += _propose(changes, elements, covered)
        except (gateway.LLMUnavailable, gateway.LLMBadOutput) as exc:
            log.warning("AI suggestions skipped: %s", exc)

    for i, r in enumerate(rows, 1):
        r.id = f"I{i}"
    return rows
