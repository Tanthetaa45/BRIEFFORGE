"""
WHAT THIS FILE IS FOR
  HTTP endpoint that downloads the finalised brief: GET /sessions/{id}/export?fmt=pdf|xlsx|csv|png.
  STUB: router only; implementation is Somya's task 3.

WHERE IT SITS IN THE WORKFLOW
  browser -> main.py -> this router -> graph.get_state -> export/pdf_brief.py or export/annotate.py -> file

ON THE FRONTEND
  Step 4 "Export": the four download buttons.

Owner: Somya. Contract: docs/CONTRACTS.md.
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/sessions", tags=["export"])
