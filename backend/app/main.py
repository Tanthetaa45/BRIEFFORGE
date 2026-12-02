"""FastAPI entrypoint. Owner: Tanmay.

All routers are registered here once, up front, so no track needs to edit this file:
add endpoints inside your own router module instead.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import ALLOWED_ORIGIN
from .routes import export, review, sessions

app = FastAPI(title="BriefForge", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=[ALLOWED_ORIGIN], allow_methods=["*"], allow_headers=["*"])

app.include_router(sessions.router)   # Somya
app.include_router(review.router)     # Somya
app.include_router(export.router)     # Somya


@app.get("/health")
def health():
    return {"status": "ok"}
