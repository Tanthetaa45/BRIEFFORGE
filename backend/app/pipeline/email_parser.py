"""
WHAT THIS FILE IS FOR
  Turns the product team's informal email into numbered sentences (S1..Sn) and a list of ATOMIC
  changes (C1..Cn): one item per element changed ("oil and honey" = two items). The LLM reads the
  English; code then checks every quote is an exact substring of the email, every number in a
  value appears in the email, and merges duplicates. Must yield C1-C5 for the sample.
  STUB: signatures only; implementation is Tanmay's task 2.

WHERE IT SITS IN THE WORKFLOW
  graph node `parse_email` -> split_sentences() + parse_email() -> state.changes
      -> locator.py (where on the pack) -> ripple.py (what else follows) -> conflicts.py
  Calls the LLM only through llm/gateway.complete_json with prompts.EMAIL_PARSER.

ON THE FRONTEND
  Step 1 "Upload": the email box shows sentence numbers S1..S5 from split_sentences().
  Step 2 "Check" -> "Changes found" tab: one card per EmailChange, with the quoted sentence it came
  from, grouped by theme (weight / recipe / copy / barcode).

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from ..models import EmailChange, Sentence


def split_sentences(email_text: str) -> list[Sentence]:
    raise NotImplementedError


def parse_email(email_text: str) -> tuple[list[Sentence], list[EmailChange]]:
    """Must yield C1–C5 for the sample (see tests/fixtures/sample_state.json)."""
    raise NotImplementedError
