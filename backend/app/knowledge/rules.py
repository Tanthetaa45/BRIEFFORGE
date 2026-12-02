"""Loads and validates the YAML ripple rule pack."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

RULES_PATH = Path(__file__).with_name("ripple_rules.yaml")


class Rule(BaseModel):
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
    version: int
    rules: list[Rule]
    ingredient_classes: dict[str, list[str]]

    def classes_of(self, text: str | None) -> set[str]:
        t = (text or "").lower()
        return {c for c, words in self.ingredient_classes.items() if any(w in t for w in words)}


@lru_cache
def load_rules(path: str | None = None) -> RulePack:
    data = yaml.safe_load(Path(path or RULES_PATH).read_text())
    pack = RulePack(**data)
    ids = [r.id for r in pack.rules]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate rule ids")
    return pack
