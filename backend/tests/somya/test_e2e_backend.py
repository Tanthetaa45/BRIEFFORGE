"""
WHAT THIS FILE IS FOR
  End-to-end backend integration and cross-endpoint regression tests for BriefForge (Part 8).
  Exercises the complete HTTP lifecycle through FastAPI TestClient(app) — from session creation
  through artwork retrieval, SSE analysis, Q&A resume, row review, manual rows, finalization,
  lock enforcement, and all four export formats — offline with deterministic fixtures.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest -> TestClient(app) -> routes/{sessions,review,export}.py -> graph.py -> db.py.

ON THE FRONTEND
  Guards the entire Step 1 -> Step 2 -> Step 3 -> Step 4 user journey over real HTTP contracts.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import Engine

from app import config, graph
from app.llm import gateway
from app.main import app
from app.pipeline import extract as extract_mod
from app.routes import export as export_route


@pytest.fixture
def client(
    isolated_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    """FastAPI TestClient with isolated SQLite DB, upload/cache dirs, and offline LLM mode."""
    _ = isolated_db
    for name, attr in (("sessions", "SESSIONS_DIR"), ("cache", "CACHE_DIR"), ("llm", "LLM_CACHE_DIR")):
        d = tmp_path / name
        d.mkdir()
        monkeypatch.setattr(config, attr, d)
        if name == "cache":
            monkeypatch.setattr(extract_mod, "CACHE_DIR", d)
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)
    return TestClient(app)


def _parse_sse_stages(raw_text: str) -> list[dict[str, Any]]:
    assert raw_text.endswith("\n\n")
    events: list[dict[str, Any]] = []
    for chunk in raw_text.split("\n\n"):
        if not chunk or chunk.startswith(":"):
            continue
        assert chunk.startswith("data: ")
        events.append(json.loads(chunk[len("data: "):]))
    return events


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_full_sample_lifecycle_end_to_end(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Health check & sample session creation
    assert client.get("/health").json() == {"status": "ok"}
    sample_pdf = config.SAMPLES_DIR / "artwork.pdf"
    sample_hash_before = _sha256(sample_pdf)

    res_create = client.post("/sessions/sample")
    assert res_create.status_code == 200
    session_id = res_create.json()["session_id"]

    # 2. Pre-analysis state, elements, and page render
    st0 = client.get(f"/sessions/{session_id}/state")
    assert st0.status_code == 200
    assert st0.json()["status"] == "analyzing"
    assert "pdf_path" not in st0.json() and "sheet_path" not in st0.json()

    elems = client.get(f"/sessions/{session_id}/elements")
    assert elems.status_code == 200
    assert len(elems.json()["elements"]) > 0
    assert len(elems.json()["page_sizes"]) == 1

    page_png = client.get(f"/sessions/{session_id}/pages/1.png?dpi=72")
    assert page_png.status_code == 200
    assert page_png.headers["content-type"] == "image/png"
    assert page_png.content.startswith(b"\x89PNG\r\n\x1a\n")

    # 3. Start analysis over SSE -> pauses at needs_input
    sse1 = client.get(f"/sessions/{session_id}/analyze")
    assert sse1.status_code == 200
    evs1 = _parse_sse_stages(sse1.text)
    assert [e["stage"] for e in evs1] == [
        "extract",
        "parse_email",
        "locate",
        "ripple",
        "conflicts",
        "needs_input",
    ]

    # 4. Retrieve issues & submit answers (must not run graph synchronously)
    issues = client.get(f"/sessions/{session_id}/issues")
    assert issues.status_code == 200
    assert len(issues.json()["conflicts"]) >= 1
    assert len(issues.json()["questions"]) == 5

    ans = client.post(
        f"/sessions/{session_id}/answers",
        json={"answers": {"Q-SERVING": "40 g", "K3": "Remove the claim"}},
    )
    assert ans.status_code == 200
    assert ans.json() == {"status": "needs_input"}
    assert client.get(f"/sessions/{session_id}/state").json()["status"] == "needs_input"

    # 5. Reconnect /analyze to resume -> pauses at rows_ready
    sse2 = client.get(f"/sessions/{session_id}/analyze")
    assert sse2.status_code == 200
    evs2 = _parse_sse_stages(sse2.text)
    assert evs2[0]["stage"] == "ask_user"
    assert evs2[-1]["stage"] == "rows_ready"

    # 6. Retrieve brief & perform accept / edit / reject / defer + manual row
    brief_initial = client.post(f"/sessions/{session_id}/brief")
    assert brief_initial.status_code == 200
    rows = brief_initial.json()["rows"]
    assert len(rows) >= 4

    edited_val = "600 g (E2E verified)"
    assert (
        client.patch(
            f"/sessions/{session_id}/rows/{rows[0]['id']}",
            json={"status": "edited", "new_value": edited_val},
        ).status_code
        == 200
    )
    reject_row = next(r for r in rows[1:] if r.get("element_ids"))
    assert (
        client.patch(
            f"/sessions/{session_id}/rows/{reject_row['id']}",
            json={"status": "rejected"},
        ).status_code
        == 200
    )
    defer_row = next(r for r in rows[1:] if r["id"] != reject_row["id"])
    assert (
        client.patch(
            f"/sessions/{session_id}/rows/{defer_row['id']}",
            json={"status": "deferred"},
        ).status_code
        == 200
    )

    # Finalize while rows are still pending -> 409 {"pending": [...]}
    res_409 = client.post(f"/sessions/{session_id}/finalize")
    assert res_409.status_code == 409
    assert len(res_409.json()["pending"]) > 0

    for row in rows[1:]:
        if row["id"] not in (reject_row["id"], defer_row["id"]):
            assert (
                client.patch(
                    f"/sessions/{session_id}/rows/{row['id']}",
                    json={"status": "accepted"},
                ).status_code
                == 200
            )

    manual_res = client.post(
        f"/sessions/{session_id}/rows",
        json={
            "element": "E2E Manual Check",
            "current_value": "Old mark",
            "new_value": "New mark",
            "location": "Bottom flap, page 1",
            "reason": "Added during E2E review",
        },
    )
    assert manual_res.status_code == 200
    manual_id = manual_res.json()["id"]

    # Export before finalization -> 409
    assert client.get(f"/sessions/{session_id}/export?fmt=csv").status_code == 409

    # Verify brief reflects all mutations and Do-Not-Change update
    brief_updated = client.post(f"/sessions/{session_id}/brief").json()
    by_id = {r["id"]: r for r in brief_updated["rows"]}
    assert by_id[rows[0]["id"]]["new_value"] == edited_val
    assert by_id[reject_row["id"]]["status"] == "rejected"
    assert by_id[defer_row["id"]]["status"] == "deferred"
    assert manual_id in by_id
    assert any(g["group"] == "Rejected changes" for g in brief_updated["do_not_change"])

    # 7. Finalize & verify lock enforcement
    fin = client.post(f"/sessions/{session_id}/finalize")
    assert fin.status_code == 200
    assert fin.json() == {"final_version": 1}

    st_final = client.get(f"/sessions/{session_id}/state").json()
    assert st_final["status"] == "final"
    assert st_final["final_version"] == 1

    assert client.post(f"/sessions/{session_id}/answers", json={"answers": {}}).status_code == 400
    assert client.patch(f"/sessions/{session_id}/rows/{rows[0]['id']}", json={"status": "accepted"}).status_code == 400
    assert (
        client.post(
            f"/sessions/{session_id}/rows",
            json={
                "element": "Late row",
                "current_value": "A",
                "new_value": "B",
                "location": "Front",
                "reason": "Too late",
            },
        ).status_code
        == 400
    )
    assert client.post(f"/sessions/{session_id}/finalize").status_code == 400

    sse_done = client.get(f"/sessions/{session_id}/analyze")
    assert [e["stage"] for e in _parse_sse_stages(sse_done.text)] == ["done"]

    # 8. Export all 4 formats & verify content, state immutability, and temp cleanup
    export_dirs: list[Path] = []

    def _tracked_dir() -> Path:
        d = tmp_path / f"e2e_exp_{len(export_dirs)}"
        d.mkdir()
        export_dirs.append(d)
        return d

    monkeypatch.setattr(export_route, "_make_export_dir", _tracked_dir)

    r_csv = client.get(f"/sessions/{session_id}/export?fmt=csv")
    assert r_csv.status_code == 200
    csv_text = r_csv.content.decode("utf-8-sig")
    csv_rows = list(csv.reader(io.StringIO(csv_text)))
    assert any(edited_val in row for row in csv_rows)
    assert any("E2E Manual Check" in row for row in csv_rows)
    assert any("Rejected changes" in row for row in csv_rows)

    r_xlsx = client.get(f"/sessions/{session_id}/export?fmt=xlsx")
    assert r_xlsx.status_code == 200
    wb = load_workbook(io.BytesIO(r_xlsx.content))
    try:
        assert wb.sheetnames == ["Change Brief", "Do Not Change"]
        brief_cells = [str(c) for row in wb["Change Brief"].iter_rows(values_only=True) for c in row]
        assert edited_val in brief_cells
        assert "E2E Manual Check" in brief_cells
    finally:
        wb.close()

    r_pdf = client.get(f"/sessions/{session_id}/export?fmt=pdf")
    assert r_pdf.status_code == 200
    with pymupdf.open(stream=r_pdf.content, filetype="pdf") as doc:
        pdf_text = "\n".join(str(doc[i].get_text()) for i in range(doc.page_count))
    assert edited_val in pdf_text
    assert "E2E Manual Check" in pdf_text
    assert "Rejected changes" in pdf_text

    r_png = client.get(f"/sessions/{session_id}/export?fmt=png")
    assert r_png.status_code == 200
    assert r_png.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(r_png.content) > 10_000

    assert client.get(f"/sessions/{session_id}/state").json() == st_final
    assert _sha256(sample_pdf) == sample_hash_before
    assert len(export_dirs) == 4 and all(not d.exists() for d in export_dirs)


def test_cross_endpoint_unknown_session_consistently_returns_404(client: TestClient) -> None:
    sid = "missing-session-id"
    expected = {"detail": f"Session '{sid}' not found."}

    responses = [
        client.get(f"/sessions/{sid}/state"),
        client.get(f"/sessions/{sid}/elements"),
        client.get(f"/sessions/{sid}/pages/1.png"),
        client.get(f"/sessions/{sid}/analyze"),
        client.get(f"/sessions/{sid}/issues"),
        client.post(f"/sessions/{sid}/brief"),
        client.post(f"/sessions/{sid}/answers", json={"answers": {}}),
        client.patch(f"/sessions/{sid}/rows/R1", json={"status": "accepted"}),
        client.post(
            f"/sessions/{sid}/rows",
            json={
                "element": "X",
                "current_value": "A",
                "new_value": "B",
                "location": "Front",
                "reason": "Check",
            },
        ),
        client.post(f"/sessions/{sid}/finalize"),
        client.get(f"/sessions/{sid}/export?fmt=csv"),
    ]
    for res in responses:
        assert res.status_code == 404, f"Expected 404 for {res.request.method} {res.request.url}"
        assert res.json() == expected


def test_uploaded_session_end_to_end_with_fake_llm(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    email_text = "Hi team, we are moving Berry Crunch from 480 g to 600 g."
    reply = {
        "changes": [
            {
                "theme": "weight",
                "action": "replace",
                "target_description": "Net weight",
                "old_value": "480 g",
                "new_value": "600 g",
                "source_sentence_ids": ["S1"],
                "source_quote": "from 480 g to 600 g",
            }
        ]
    }

    def fake_llm(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        _ = model, temperature
        return json.dumps(reply if "EMAIL (verbatim)" in messages[-1]["content"] else {"proposals": []})

    monkeypatch.setattr(config, "DEMO_OFFLINE", False)
    gateway.set_client(fake_llm)
    try:
        pdf_bytes = (config.SAMPLES_DIR / "artwork.pdf").read_bytes()
        sheet_bytes = (config.SAMPLES_DIR / "content_sheet.xlsx").read_bytes()
        res = client.post(
            "/sessions",
            files={
                "artwork": ("pack.pdf", pdf_bytes, "application/pdf"),
                "sheet": ("sheet.xlsx", sheet_bytes, "application/octet-stream"),
            },
            data={"email": email_text},
        )
        assert res.status_code == 200
        session_id = res.json()["session_id"]

        uploaded_pdf = graph.get_pdf_path(session_id)
        uploaded_hash_before = _sha256(uploaded_pdf)

        evs1 = _parse_sse_stages(client.get(f"/sessions/{session_id}/analyze").text)
        assert evs1[-1]["stage"] == "needs_input"

        assert client.post(f"/sessions/{session_id}/answers", json={"answers": {}}).status_code == 200
        evs2 = _parse_sse_stages(client.get(f"/sessions/{session_id}/analyze").text)
        assert evs2[-1]["stage"] == "rows_ready"

        rows = client.post(f"/sessions/{session_id}/brief").json()["rows"]
        assert len(rows) >= 1
        for row in rows:
            assert client.patch(f"/sessions/{session_id}/rows/{row['id']}", json={"status": "accepted"}).status_code == 200

        assert client.post(f"/sessions/{session_id}/finalize").json() == {"final_version": 1}

        r_csv = client.get(f"/sessions/{session_id}/export?fmt=csv")
        assert r_csv.status_code == 200 and "600g" in r_csv.content.decode("utf-8-sig")

        r_pdf = client.get(f"/sessions/{session_id}/export?fmt=pdf")
        assert r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF-")

        # Uploaded source artwork remains intact on disk.
        assert uploaded_pdf.is_file() and _sha256(uploaded_pdf) == uploaded_hash_before
    finally:
        gateway.set_client(None)
