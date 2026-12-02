"""
WHAT THIS FILE IS FOR
  Tests Anirban's export generators (export/annotate.py, export/pdf_brief.py) and export HTTP
  route (routes/export.py):
    * annotated PNG output from sample_state.json + real artwork.pdf;
    * designer PDF output (six-column table, Do-Not-Change list, conflicts, embedded annotated page,
      XML-character escaping such as '&');
    * XLSX multi-sheet workbook and UTF-8 CSV output;
    * GET /sessions/{id}/export?fmt=pdf|xlsx|csv|png end-to-end after finalize, plus 400/404 errors.

WHERE IT SITS IN THE WORKFLOW
  pytest -> export/* and FastAPI TestClient(app) -> routes/export.py.

ON THE FRONTEND
  Nothing visible; guarantees Step 4 Export download buttons produce valid files.
"""
from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import openpyxl
import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app import config
from app.export.annotate import annotate
from app.export.pdf_brief import brief_csv, brief_pdf, brief_xlsx
from app.main import app
from app.pipeline import extract

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_state.json"
SAMPLE_PDF = config.SAMPLES_DIR / "artwork.pdf"


@pytest.fixture(autouse=True)
def isolated_exports(isolated_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Isolate DB, uploaded session files, extraction cache, and offline LLM cache per test."""
    sessions_dir = tmp_path / "sessions"
    cache_dir = tmp_path / "cache"
    llm_dir = tmp_path / "llm"
    for d in (sessions_dir, cache_dir, llm_dir):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "SESSIONS_DIR", sessions_dir)
    monkeypatch.setattr(config, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(extract, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(config, "LLM_CACHE_DIR", llm_dir)
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)
    yield


def _consume_sse(client: TestClient, session_id: str) -> list[dict[str, Any]]:
    with client.stream("GET", f"/sessions/{session_id}/analyze") as stream:
        assert stream.status_code == 200
        raw = "".join(stream.iter_text())
    events: list[dict[str, Any]] = []
    for block in raw.strip().split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def test_export_generators_against_sample_fixture(tmp_path: Path) -> None:
    state: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))

    # 1. Annotated PNG
    png_out = annotate(state, SAMPLE_PDF, tmp_path / "annotated.png", dpi=100)
    assert png_out.exists()
    assert png_out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert png_out.stat().st_size > 10_000

    # 2. Designer PDF (includes embedded annotated page and '&' text)
    pdf_out = brief_pdf(state, SAMPLE_PDF, tmp_path / "brief.pdf")
    assert pdf_out.exists()
    assert pdf_out.read_bytes()[:5] == b"%PDF-"
    doc = pymupdf.open(pdf_out)
    try:
        assert len(doc) >= 2
        full_text = "\n".join(str(p.get_text()) for p in doc)
        assert "BriefForge" in full_text
        assert "600g" in full_text
        assert "Do-Not-Change" in full_text
        assert "Start tapping, swishing & shaking" in full_text
    finally:
        doc.close()

    # 3. XLSX workbook
    xlsx_out = brief_xlsx(state, tmp_path / "brief.xlsx")
    assert xlsx_out.exists()
    wb = openpyxl.load_workbook(xlsx_out)
    assert wb.sheetnames == ["Revision Brief", "Do Not Change", "Conflicts & Questions"]
    ws_brief = wb["Revision Brief"]
    assert ws_brief.max_row == 1 + len(state["rows"])
    assert ws_brief.cell(row=2, column=1).value == "R1"

    # 4. CSV file
    csv_out = brief_csv(state, tmp_path / "brief.csv")
    assert csv_out.exists()
    with csv_out.open("r", encoding="utf-8-sig", newline="") as f:
        parsed = list(csv.DictReader(f))
    assert len(parsed) == len(state["rows"])
    assert parsed[0]["id"] == "R1"


def test_export_http_endpoints_end_to_end() -> None:
    client = TestClient(app)
    sid = client.post("/sessions/sample").json()["session_id"]
    assert _consume_sse(client, sid)[-1]["stage"] == "needs_input"
    assert client.post(f"/sessions/{sid}/answers", json={"answers": {}}).status_code == 200
    assert _consume_sse(client, sid)[-1]["stage"] == "rows_ready"

    rows = client.post(f"/sessions/{sid}/brief").json()["rows"]
    for r in rows:
        assert client.patch(f"/sessions/{sid}/rows/{r['id']}", json={"status": "accepted"}).status_code == 200
    assert client.post(f"/sessions/{sid}/finalize").status_code == 200

    pdf_res = client.get(f"/sessions/{sid}/export?fmt=pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content[:5] == b"%PDF-"

    png_res = client.get(f"/sessions/{sid}/export?fmt=png")
    assert png_res.status_code == 200
    assert png_res.headers["content-type"] == "image/png"
    assert png_res.content[:8] == b"\x89PNG\r\n\x1a\n"

    xlsx_res = client.get(f"/sessions/{sid}/export?fmt=xlsx")
    assert xlsx_res.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_res.content))
    assert "Revision Brief" in wb.sheetnames

    csv_res = client.get(f"/sessions/{sid}/export?fmt=csv")
    assert csv_res.status_code == 200
    assert "R1" in csv_res.text

    # Error handling
    assert client.get(f"/sessions/{sid}/export?fmt=docx").status_code == 400
    assert client.get("/sessions/missing/export?fmt=pdf").status_code == 404
