"""Email -> numbered sentences + atomic EmailChange list. Post-checks: every source_quote is an exact
substring of the email; numbers in old/new values appear in the email; duplicates merged.

Owner: Tanmay. Contract: docs/CONTRACTS.md. Spec: section 4.5, 10 (M3).
"""
from __future__ import annotations

from ..models import EmailChange, Sentence


def split_sentences(email_text: str) -> list[Sentence]:
    raise NotImplementedError


def parse_email(email_text: str) -> tuple[list[Sentence], list[EmailChange]]:
    """Must yield C1–C5 for the sample (see tests/fixtures/sample_state.json)."""
    raise NotImplementedError
