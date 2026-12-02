"""Runtime configuration, read from environment (.env supported)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
SAMPLES_DIR = DATA_DIR / "samples"
CACHE_DIR = DATA_DIR / "cache"
SESSIONS_DIR = DATA_DIR / "sessions"
LLM_CACHE_DIR = DATA_DIR / "llm_cache"
for _d in (CACHE_DIR, SESSIONS_DIR, LLM_CACHE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
REASONING_MODEL = os.getenv("REASONING_MODEL", "llama-3.3-70b-versatile")
FAST_MODEL = os.getenv("FAST_MODEL", "llama-3.1-8b-instant")
DEMO_OFFLINE = os.getenv("DEMO_OFFLINE", "0") == "1"

CONF_HIGH = float(os.getenv("CONF_HIGH", "0.85"))
CONF_LOW = float(os.getenv("CONF_LOW", "0.6"))
FUZZY_THRESHOLD = int(os.getenv("FUZZY_THRESHOLD", "88"))
MAX_QUESTIONS = 6

ALLOWED_ORIGIN = os.getenv("ALLOWED_ORIGIN", "http://localhost:3000")
DB_URL = os.getenv("DB_URL", f"sqlite:///{DATA_DIR / 'briefforge.db'}")
