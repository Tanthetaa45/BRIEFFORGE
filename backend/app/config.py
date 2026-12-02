"""
WHAT THIS FILE IS FOR
  One place for every setting: data folders, which LLM provider and models to use, confidence
  thresholds, CORS origin, database URL. Values come from the project-root .env file (never
  committed) with safe defaults, so code elsewhere just does `from app import config`.

WHERE IT SITS IN THE WORKFLOW
  Imported first by everything else:
    main.py        -> ALLOWED_ORIGIN (CORS)
    extract.py     -> CACHE_DIR (extraction + page PNG cache)
    llm/gateway.py -> LLM_PROVIDER, *_API_KEY, REASONING_MODEL, FAST_MODEL, MODEL_FALLBACKS,
                      DEMO_OFFLINE, LLM_CACHE_DIR
    locator.py     -> FUZZY_THRESHOLD
    conflicts.py   -> MAX_QUESTIONS
    assemble.py / frontend -> CONF_HIGH / CONF_LOW (green / amber / red confidence chips)
    db.py          -> DB_URL
  Shared file: owned by Tanmay; teammates request changes (see TEAM.md).

ON THE FRONTEND
  Nothing directly. Indirectly: CONF_HIGH / CONF_LOW decide which brief rows show an amber
  "check this" or red "low confidence" chip, and ALLOWED_ORIGIN must match the frontend URL or
  the browser blocks every API call.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]   # .../Esko AIForge (backend/app/config.py -> up 2)
load_dotenv(ROOT / ".env")                   # copies .env values into os.environ (real env vars win)

# ---- data folders (all under <root>/data; created on import so nothing fails on a fresh clone)
DATA_DIR = ROOT / "data"
SAMPLES_DIR = DATA_DIR / "samples"           # committed hackathon inputs: artwork.pdf, content_sheet.xlsx, email.txt
CACHE_DIR = DATA_DIR / "cache"               # extraction JSON + page PNGs per PDF hash (git-ignored)
SESSIONS_DIR = DATA_DIR / "sessions"         # uploaded files per session (git-ignored)
LLM_CACHE_DIR = DATA_DIR / "llm_cache"       # saved LLM replies; committed so the demo runs offline
for _d in (CACHE_DIR, SESSIONS_DIR, LLM_CACHE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---- LLM provider and models
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()   # gemini | groq
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
# (reasoning model, fast model) per provider. Reasoning = email parsing + ripple proposals;
# fast = short adjudication / wording tasks.
_DEFAULT_MODELS = {
    "gemini": ("gemini-3.5-flash", "gemini-3.5-flash-lite"),
    "groq": ("llama-3.3-70b-versatile", "llama-3.1-8b-instant"),
}
# `or` (not a getenv default) so an EMPTY line like `REASONING_MODEL=` in .env still means "use the default".
REASONING_MODEL = os.getenv("REASONING_MODEL") or _DEFAULT_MODELS.get(LLM_PROVIDER, _DEFAULT_MODELS["gemini"])[0]
FAST_MODEL = os.getenv("FAST_MODEL") or _DEFAULT_MODELS.get(LLM_PROVIDER, _DEFAULT_MODELS["gemini"])[1]
# Tried in order when the requested model is overloaded (429/503/timeout) or retired (404).
_DEFAULT_FALLBACKS = {
    "gemini": "gemini-3-flash-preview,gemini-3.5-flash-lite,gemini-3.1-flash-lite",
    "groq": "llama-3.1-8b-instant",
}
MODEL_FALLBACKS = [m.strip() for m in (os.getenv("MODEL_FALLBACKS") or _DEFAULT_FALLBACKS.get(LLM_PROVIDER, "")).split(",")
                   if m.strip()]
# DEMO_OFFLINE=1 -> the gateway only replays data/llm_cache; it never touches the network.
DEMO_OFFLINE = os.getenv("DEMO_OFFLINE", "0") == "1"

# ---- trust thresholds
CONF_HIGH = float(os.getenv("CONF_HIGH", "0.85"))   # >= this: normal row, may be bulk-accepted
CONF_LOW = float(os.getenv("CONF_LOW", "0.6"))      # <  this: red, never pre-accepted
FUZZY_THRESHOLD = int(os.getenv("FUZZY_THRESHOLD", "88"))   # RapidFuzz partial_ratio needed for a fuzzy match
MAX_QUESTIONS = 6                                    # never ask the user more than this at once

# ---- web + storage
ALLOWED_ORIGIN = os.getenv("ALLOWED_ORIGIN", "http://localhost:3000")   # the Next.js dev server
DB_URL = os.getenv("DB_URL", f"sqlite:///{DATA_DIR / 'briefforge.db'}")  # swap for a Postgres URL in production
