"""GET /sessions/{id}/export?fmt=pdf|xlsx|csv|png — calls export/*.

Owner: Somya. Contract: docs/CONTRACTS.md. Spec: section 7.2, 10 (M10).
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/sessions", tags=["export"])
