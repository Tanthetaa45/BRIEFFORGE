"""
WHAT THIS FILE IS FOR
  Loads knowledge/ripple_rules.yaml and validates it into typed Rule objects, once (cached).
  Also answers "which ingredient classes does this text mention?" (sweetener, oil, animal,
  allergen) so rules can trigger on, e.g., "honey replaced by date syrup" = sweetener change.

WHERE IT SITS IN THE WORKFLOW
  ripple.py -> load_rules() -> for each requested change, pick the rules whose trigger matches
            -> run each rule's handler -> ImpliedChange rows.
  A typo in the YAML (missing field, duplicate id) fails here at startup, not mid-demo.

ON THE FRONTEND
  Indirectly: every "Implied (rule)" row's Source column shows a rule id from here, e.g.
  "Rule R-WEIGHT-03", and its Reason column comes from the rule's `reason` text.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

RULES_PATH = Path(__file__).with_name("ripple_rules.yaml")


class Rule(BaseModel):
    """One ripple rule as written in the YAML (see the field comments there)."""
    id: str
    name: str
    trigger: dict
    targets: list[str] = Field(default_factory=list)
    handler: str
    confidence: float
    reason: str
    question: str | None = None
    threshold: float | None = None


class RulePack(BaseModel):
    """The whole YAML file: rules plus the ingredient vocabularies they trigger on."""
    version: int
    rules: list[Rule]
    ingredient_classes: dict[str, list[str]]
    ingredient_imagery: dict[str, list[str]] = Field(default_factory=dict)   # ingredient -> picture words

    def classes_of(self, text: str | None) -> set[str]:
        """Ingredient classes mentioned in text: classes_of("date syrup") -> {"sweetener"}."""
        t = (text or "").lower()
        return {c for c, words in self.ingredient_classes.items() if any(w in t for w in words)}


@lru_cache   # parse the YAML once per process
def load_rules(path: str | None = None) -> RulePack:
    data = yaml.safe_load(Path(path or RULES_PATH).read_text())
    pack = RulePack(**data)
    ids = [r.id for r in pack.rules]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate rule ids")
    return pack
