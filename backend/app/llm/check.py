"""
WHAT THIS FILE IS FOR
  A one-command live smoke test of the LLM setup: is a key configured, can the reasoning model and
  the fast model answer a tiny JSON request? Never prints the key. Bypasses the cache so it really
  hits the network.

    cd backend && ../.venv/bin/python -m app.llm.check

WHERE IT SITS IN THE WORKFLOW
  Developer tool only — nothing imports it. Run it after editing .env, before a demo, or when the
  app reports "AI service busy". Uses config.py + gateway.py exactly like the real pipeline does,
  including the model fallback chain.

ON THE FRONTEND
  Nothing. Terminal output only: "reasoning: OK -> {...}" / "fast: FAILED -> <reason>".
"""
from __future__ import annotations

import sys

from .. import config
from . import gateway


def main() -> int:
    # Which key matters depends on the provider chosen in .env.
    key = config.GEMINI_API_KEY if config.LLM_PROVIDER == "gemini" else config.GROQ_API_KEY
    print(f"provider : {config.LLM_PROVIDER}")
    print(f"key set  : {'yes' if key else 'NO — add it to .env'}")
    print(f"models   : reasoning={config.REASONING_MODEL}  fast={config.FAST_MODEL}")
    if not key:
        return 1
    ok = True
    for label, model in (("reasoning", config.REASONING_MODEL), ("fast", config.FAST_MODEL)):
        try:
            out = gateway.complete_json(
                "Reply with JSON only.", 'Return {"status": "ok", "sum": 2+3} with sum computed.',
                model=model, use_cache=False)   # use_cache=False: prove the network path works
            print(f"{label:9}: OK  -> {out}")
        except Exception as exc:  # noqa: BLE001
            ok = False
            print(f"{label:9}: FAILED -> {type(exc).__name__}: {str(exc)[:300]}")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
