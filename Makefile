# WHAT THIS FILE IS FOR
#   Short commands for the whole team so nobody has to remember long paths:
#     make setup     create the Python 3.12 virtualenv and install backend dependencies
#     make backend   run the FastAPI server on :8000 with auto-reload
#     make frontend  run the Next.js dev server on :3000
#     make dev       run both together
#     make test      run the whole backend test suite
#     make typecheck run pyright (the checker behind VS Code red underlines); must report 0 errors
#     make demo      run the sample end to end in the terminal and print the brief
#     make demo-offline  same, from cached LLM replies only (no network, no API key)
#     make db-migrate / db-revision m="msg"   apply migrations / create a new one (autogenerate)
#     make db-reset  delete the local SQLite data (data/briefforge.db + data/checkpoints.db)
#     make eval      run the evaluation set (data/eval/cases.yaml) on the live model
#     make eval-offline  same, from cached replies only
#     make eval-artworks  the 15 real-world artworks suite (16 cases) (data/eval/artworks/cases.yaml), live
#     make eval-artworks-offline  same, from cached replies only
#     make eval-heldout   the held-out suite (data/eval/heldout/cases.yaml): never tuned on, live
#     make eval-heldout-offline  same, from cached replies only
#
# WHERE IT SITS IN THE WORKFLOW
#   Entry point for every developer action; backend/requirements.txt feeds `setup`,
#   backend/app/main.py is what `backend` serves, backend/tests/ is what `test` runs.
#
# ON THE FRONTEND
#   `make dev` is how the app is started for the demo: open http://localhost:3000.
#   Windows without make: README -> "Command reference" lists the PowerShell equivalent of every target.

# The virtualenv's Python lives in bin/ on macOS and Linux, in Scripts/ on Windows. On Windows run `make`
# from Git Bash (or use WSL2); the recipes need a POSIX shell for `cd … &&`, `VAR=1 cmd` and `rm -f`.
ifeq ($(OS),Windows_NT)
PY=.venv/Scripts/python.exe
else
PY=.venv/bin/python
endif

# These are commands, not files. Without .PHONY, `make backend` does nothing because a folder
# called backend/ already exists, so make thinks the target is "up to date".
.PHONY: setup backend frontend dev test typecheck demo demo-offline db-migrate db-revision db-reset eval eval-offline eval-artworks eval-artworks-offline eval-heldout eval-heldout-offline

setup:
	uv venv --allow-existing --python 3.12 .venv && uv pip install --python $(PY) -r backend/requirements.txt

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

ALEMBIC=cd backend && ../$(PY) -m alembic -c alembic.ini

db-migrate:
	$(ALEMBIC) upgrade head

db-revision:
	$(ALEMBIC) revision --autogenerate -m "$(m)"

db-reset:
	rm -f data/briefforge.db data/checkpoints.db
	$(ALEMBIC) upgrade head

eval:
	cd backend && ../$(PY) -m app.evaluate

eval-offline:
	cd backend && DEMO_OFFLINE=1 ../$(PY) -m app.evaluate

eval-artworks:
	cd backend && ../$(PY) -m app.evaluate --suite ../data/eval/artworks/cases.yaml

eval-artworks-offline:
	cd backend && DEMO_OFFLINE=1 ../$(PY) -m app.evaluate --suite ../data/eval/artworks/cases.yaml

eval-heldout:
	cd backend && ../$(PY) -m app.evaluate --suite ../data/eval/heldout/cases.yaml

eval-heldout-offline:
	cd backend && DEMO_OFFLINE=1 ../$(PY) -m app.evaluate --suite ../data/eval/heldout/cases.yaml
