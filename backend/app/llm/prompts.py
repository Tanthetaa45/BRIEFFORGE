"""
WHAT THIS FILE IS FOR
  The three system prompts, kept verbatim from the spec (section 4.5) so behaviour is reviewable in
  one place: EMAIL_PARSER (email -> atomic changes), CANDIDATE_ADJUDICATOR (pick which candidate
  elements a change applies to, IDs only), IMPLICATION_PROPOSER (suggest extra affected elements).
  STUB: strings are empty until the email parser / ripple engine are built.

WHERE IT SITS IN THE WORKFLOW
  email_parser.py -> EMAIL_PARSER        -> gateway.complete_json(REASONING_MODEL)
  locator.py      -> CANDIDATE_ADJUDICATOR -> gateway.complete_json(FAST_MODEL)
  ripple.py       -> IMPLICATION_PROPOSER  -> gateway.complete_json(REASONING_MODEL)
  Changing a prompt changes the LLM cache key, so cached demo replies must be regenerated.

ON THE FRONTEND
  Nothing directly; the wording of these prompts decides the quality of the "Changes found" list
  and of the purple "AI-suggested" rows.

Owner: Tanmay. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

EMAIL_PARSER = ""
CANDIDATE_ADJUDICATOR = ""
IMPLICATION_PROPOSER = ""
