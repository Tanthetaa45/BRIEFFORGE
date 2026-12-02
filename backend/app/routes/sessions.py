"""POST /sessions, POST /sessions/sample, GET /sessions/{id}/analyze (SSE), /elements, /pages/{n}.png,
/changes, /issues. Event and payload shapes: docs/CONTRACTS.md.

Owner: Somya. Contract: docs/CONTRACTS.md. Spec: section 7, 10 (M8).
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/sessions", tags=["sessions"])
