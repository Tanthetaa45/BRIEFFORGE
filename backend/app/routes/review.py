"""POST /answers, POST /brief, PATCH /rows/{row_id}, POST /rows, POST /finalize (409 while rows pending).

Owner: Somya. Contract: docs/CONTRACTS.md. Spec: section 7.2.
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/sessions", tags=["review"])
