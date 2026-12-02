PY=.venv/bin/python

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
