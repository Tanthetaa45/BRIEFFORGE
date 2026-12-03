"""
WHAT THIS FILE IS FOR
  The FastAPI application object: CORS, the /health check, and the registration of every router.
  All routers are registered here once, up front, so no teammate ever needs to edit this file —
  new endpoints go inside their own router module (routes/*.py).

WHERE IT SITS IN THE WORKFLOW
  `make backend` -> uvicorn app.main:app --port 8000 -> this file builds `app`
      -> routes/sessions.py  (create session, sample, analyze over SSE, elements, page PNGs)   [Anirban]
      -> routes/review.py    (answers, row accept/edit/reject, finalize)                       [Anirban]
      -> routes/export.py    (PDF / XLSX / CSV / annotated PNG downloads)                      [Anirban]
  Those routes call graph.py (Tanmay), which calls the pipeline stages.
  Owner: Tanmay.

ON THE FRONTEND
  Every API call from the Next.js app lands here first. If CORS is wrong, the browser console shows
  "blocked by CORS policy" and nothing loads. /health lets the UI show "Backend: connected".
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import ALLOWED_ORIGIN
from .routes import export, google_auth, review, sessions

app = FastAPI(title="BriefForge", version="0.1.0")
# Only the frontend's origin may call the API from a browser (curl/tests are unaffected by CORS).
app.add_middleware(
    CORSMiddleware,
    allow_origins=[ALLOWED_ORIGIN],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-BriefForge-Final-Version"],
)

app.include_router(sessions.router)   # Anirban
app.include_router(review.router)     # Anirban
app.include_router(export.router)     # Anirban
app.include_router(google_auth.router)  # Decoupled Google OAuth (Shivang)


@app.get("/health")
def health() -> dict[str, str]:
    # Liveness probe: no dependencies touched, so it answers even if the LLM or DB is down.
    return {"status": "ok"}
