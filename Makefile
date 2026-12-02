# WHAT THIS FILE IS FOR
#   Short commands for the whole team so nobody has to remember long paths:
#     make setup     create the Python 3.12 virtualenv and install backend dependencies
#     make backend   run the FastAPI server on :8000 with auto-reload
#     make frontend  run the Next.js dev server on :3000 (once frontend/ exists)
#     make dev       run both together
#     make test      run the whole backend test suite
#     make typecheck run pyright (the checker behind VS Code red underlines); must report 0 errors
#     make demo      run the sample end to end in the terminal and print the brief
#     make demo-offline  same, from cached LLM replies only (no network, no API key)
#
# WHERE IT SITS IN THE WORKFLOW
#   Entry point for every developer action; backend/requirements.txt feeds `setup`,
#   backend/app/main.py is what `backend` serves, backend/tests/ is what `test` runs.
#
# ON THE FRONTEND
#   `make dev` is how the app is started for the demo: open http://localhost:3000.

PY=.venv/bin/python

# These are commands, not files. Without .PHONY, `make backend` does nothing because a folder
# called backend/ already exists, so make thinks the target is "up to date".
.PHONY: setup backend frontend dev test typecheck demo demo-offline

setup:
	uv venv --python 3.12 .venv && uv pip install --python $(PY) -r backend/requirements.txt

backend:
	cd backend && ../$(PY) -m uvicorn app.main:app --reload --port 8000

frontend:
	cd frontend && npm run dev

dev:
	$(MAKE) -j2 backend frontend

test:
	cd backend && ../$(PY) -m pytest -q

typecheck:
	$(PY) -m pyright

demo:
	cd backend && ../$(PY) -m app.demo --finalize

demo-offline:
	cd backend && DEMO_OFFLINE=1 ../$(PY) -m app.demo --finalize
