"""
WHAT THIS FILE IS FOR
  HTTP API tests for GET /sessions/{session_id}/export?fmt=pdf|xlsx|csv|png in
  backend/app/routes/export.py, exercising real export generators against finalized
  sessions in an isolated SQLite database.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest -> TestClient(app) -> routes/export.py -> export/pdf_brief.py + annotate.py.

ON THE FRONTEND
  Guards the four download buttons in Step 4 ("Export").
"""
from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import Engine

from app import config, graph
from app.main import app
from app.pipeline import extract as extract_mod
from app.routes import export as export_route


@pytest.fixture
def client(
    isolated_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    """FastAPI TestClient with isolated DB, caches, and offline LLM mode."""
    _ = isolated_db
    for name, attr in (("sessions", "SESSIONS_DIR"), ("cache", "CACHE_DIR"), ("llm", "LLM_CACHE_DIR")):
        d = tmp_path / name
        d.mkdir()
        monkeypatch.setattr(config, attr, d)
        if name == "cache":
            monkeypatch.setattr(extract_mod, "CACHE_DIR", d)
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)
    return TestClient(app)


def _create_finalized_session(client: TestClient) -> tuple[str, str]:
    """Create a sample session, apply one edit and one rejection, accept the rest, and finalize."""
    session_id = client.post("/sessions/sample").json()["session_id"]
    events = list(graph.stream_events(session_id))
    assert events[-1]["stage"] == "needs_input"
    graph.submit_answers(session_id, {})
    events2 = list(graph.stream_events(session_id))
    assert events2[-1]["stage"] == "rows_ready"

    rows = graph.get_state(session_id).get("rows", [])
    edited_value = "600 g (final reviewer edit)"
    client.patch(
        f"/sessions/{session_id}/rows/{rows[0]['id']}",
        json={"status": "edited", "new_value": edited_value},
    )
    reject_row = next(r for r in rows[1:] if r.get("element_ids"))
    client.patch(f"/sessions/{session_id}/rows/{reject_row['id']}", json={"status": "rejected"})
    for row in rows[1:]:
        if row["id"] != reject_row["id"]:
            client.patch(f"/sessions/{session_id}/rows/{row['id']}", json={"status": "accepted"})

    res_fin = client.post(f"/sessions/{session_id}/finalize")
    assert res_fin.status_code == 200
    return session_id, edited_value


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_export_all_four_formats_valid_headers_content_and_cleanup(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id, edited_value = _create_finalized_session(client)
    state_before = dict(graph.get_state(session_id))
    pdf_path = graph.get_pdf_path(session_id)
    pdf_hash_before = _sha256(pdf_path)

    created_dirs: list[Path] = []

    def _tracked_export_dir() -> Path:
        d = tmp_path / f"export_tmp_{len(created_dirs)}"
        d.mkdir()
        created_dirs.append(d)
        return d

    monkeypatch.setattr(export_route, "_make_export_dir", _tracked_export_dir)

    # 1. CSV
    res_csv = client.get(f"/sessions/{session_id}/export?fmt=csv")
    assert res_csv.status_code == 200
    assert res_csv.headers["content-type"].startswith("text/csv")
    assert f"briefforge-brief-{session_id}.csv" in res_csv.headers["content-disposition"]
    csv_rows = list(csv.reader(io.StringIO(res_csv.content.decode("utf-8-sig"))))
    assert any(edited_value in row for row in csv_rows)
    assert any("DO NOT CHANGE" in row for row in csv_rows)
    assert any("Rejected changes" in row for row in csv_rows)

    # 2. XLSX
    res_xlsx = client.get(f"/sessions/{session_id}/export?fmt=xlsx")
    assert res_xlsx.status_code == 200
    assert (
        res_xlsx.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert f"briefforge-brief-{session_id}.xlsx" in res_xlsx.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(res_xlsx.content))
    try:
        assert wb.sheetnames == ["Change Brief", "Do Not Change"]
        brief_vals = list(wb["Change Brief"].iter_rows(values_only=True))
        dnc_vals = list(wb["Do Not Change"].iter_rows(values_only=True))
        assert any(edited_value in [str(c) for c in row] for row in brief_vals)
        assert any(row[0] == "Rejected changes" for row in dnc_vals)
    finally:
        wb.close()

    # 3. PDF
    res_pdf = client.get(f"/sessions/{session_id}/export?fmt=pdf")
    assert res_pdf.status_code == 200
    assert res_pdf.headers["content-type"] == "application/pdf"
    assert f"briefforge-brief-{session_id}.pdf" in res_pdf.headers["content-disposition"]
    assert res_pdf.content.startswith(b"%PDF-")
    with pymupdf.open(stream=res_pdf.content, filetype="pdf") as doc:
        assert doc.page_count >= 1
        text = "\n".join(str(doc[i].get_text()) for i in range(doc.page_count))
    assert edited_value in text
    assert "Rejected changes" in text

    # 4. PNG
    res_png = client.get(f"/sessions/{session_id}/export?fmt=png")
    assert res_png.status_code == 200
    assert res_png.headers["content-type"] == "image/png"
    assert f"briefforge-annotated-{session_id}.png" in res_png.headers["content-disposition"]
    assert res_png.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(res_png.content) > 10_000

    # State and original artwork PDF must remain untouched; temp export dirs must be cleaned up.
    assert dict(graph.get_state(session_id)) == state_before
    assert _sha256(pdf_path) == pdf_hash_before
    assert len(created_dirs) == 4
    assert all(not d.exists() for d in created_dirs)


def test_export_unknown_session_returns_404(client: TestClient) -> None:
    res = client.get("/sessions/unknown-id/export?fmt=pdf")
    assert res.status_code == 404
    assert res.json() == {"detail": "Session 'unknown-id' not found."}


def test_export_non_final_session_returns_409_without_finalizing(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    # Analyzing
    res1 = client.get(f"/sessions/{session_id}/export?fmt=csv")
    assert res1.status_code == 409
    assert graph.get_state(session_id).get("status") == "analyzing"

    # In review
    list(graph.stream_events(session_id))
    graph.submit_answers(session_id, {})
    list(graph.stream_events(session_id))
    res2 = client.get(f"/sessions/{session_id}/export?fmt=pdf")
    assert res2.status_code == 409
    assert graph.get_state(session_id).get("status") == "in_review"


@pytest.mark.parametrize("query", ["", "?fmt=docx", "?fmt=zip"])
def test_export_missing_or_unsupported_format_returns_422(client: TestClient, query: str) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]
    res = client.get(f"/sessions/{session_id}/export{query}")
    assert res.status_code == 422


def test_export_generator_failure_returns_sanitized_500_and_cleans_up(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id, _ = _create_finalized_session(client)
    created_dirs: list[Path] = []

    def _tracked_export_dir() -> Path:
        d = tmp_path / "failing_export"
        d.mkdir()
        created_dirs.append(d)
        return d

    def _boom(_state: dict[str, object], _out: Path) -> Path:
        raise RuntimeError(f"disk error at {config.DATA_DIR}/secret")

    monkeypatch.setattr(export_route, "_make_export_dir", _tracked_export_dir)
    monkeypatch.setattr(export_route, "brief_csv", _boom)

    res = client.get(f"/sessions/{session_id}/export?fmt=csv")
    assert res.status_code == 500
    detail = res.json()["detail"]
    assert str(config.DATA_DIR) not in detail
    assert "Traceback" not in detail
    assert len(created_dirs) == 1 and not created_dirs[0].exists()


def test_export_rejects_missing_final_snapshot_without_falling_back_to_live_state(
    client: TestClient,
) -> None:
    session_id, _ = _create_finalized_session(client)
    # Remove final_snapshot while status remains "final" to verify strict snapshot enforcement.
    graph.app().update_state(graph._cfg(session_id), {"final_snapshot": None})  # pyright: ignore[reportPrivateUsage]

    for fmt in ("pdf", "xlsx", "csv", "png"):
        res = client.get(f"/sessions/{session_id}/export?fmt={fmt}")
        assert res.status_code == 409
        assert "snapshot" in res.json()["detail"].lower()


def test_exports_use_immutable_final_snapshot_even_if_live_state_is_mutated(
    client: TestClient,
) -> None:
    session_id, edited_value = _create_finalized_session(client)

    # Independently mutate live rows and do_not_change in the checkpoint; exports must ignore them.
    graph.app().update_state(  # pyright: ignore[reportPrivateUsage]
        graph._cfg(session_id),  # pyright: ignore[reportPrivateUsage]
        {
            "rows": [
                {
                    "id": "R999",
                    "origin": "manual",
                    "theme": "other",
                    "element": "CORRUPTED_LIVE_ROW",
                    "current_value": "BAD",
                    "new_value": "TAMPERED_LIVE_VALUE",
                    "location": "Nowhere",
                    "element_ids": [],
                    "reason": "Should never appear in export",
                    "source": "Live state",
                    "confidence": 1.0,
                    "status": "accepted",
                    "flags": [],
                }
            ],
            "do_not_change": [
                {
                    "group": "TAMPERED_LIVE_DNC",
                    "element_ids": [],
                    "items": ["BAD"],
                    "note": "Should never appear",
                }
            ],
        },
    )

    # CSV
    res_csv = client.get(f"/sessions/{session_id}/export?fmt=csv")
    assert res_csv.status_code == 200
    csv_text = res_csv.content.decode("utf-8-sig")
    assert edited_value in csv_text
    assert "TAMPERED_LIVE_VALUE" not in csv_text
    assert "TAMPERED_LIVE_DNC" not in csv_text

    # XLSX
    res_xlsx = client.get(f"/sessions/{session_id}/export?fmt=xlsx")
    assert res_xlsx.status_code == 200
    wb = load_workbook(io.BytesIO(res_xlsx.content))
    try:
        ws_brief = wb["Change Brief"]
        assert ws_brief.auto_filter.ref is not None
        brief_text = " ".join(
            str(c) for row in ws_brief.iter_rows(values_only=True) for c in row if c is not None
        )
        dnc_text = " ".join(
            str(c) for row in wb["Do Not Change"].iter_rows(values_only=True) for c in row if c is not None
        )
        assert edited_value in brief_text
        assert "TAMPERED_LIVE_VALUE" not in brief_text
        assert "TAMPERED_LIVE_DNC" not in dnc_text
    finally:
        wb.close()

    # PDF
    res_pdf = client.get(f"/sessions/{session_id}/export?fmt=pdf")
    assert res_pdf.status_code == 200
    with pymupdf.open(stream=res_pdf.content, filetype="pdf") as doc:
        pdf_text = "\n".join(str(doc[i].get_text()) for i in range(doc.page_count))
    assert edited_value in pdf_text
    assert "Page 1" in pdf_text
    assert "TAMPERED_LIVE_VALUE" not in pdf_text
    assert "TAMPERED_LIVE_DNC" not in pdf_text

    # PNG
    res_png = client.get(f"/sessions/{session_id}/export?fmt=png")
    assert res_png.status_code == 200
    assert res_png.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_multipage_png_export_returns_zip_with_all_annotated_pages(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id, _ = _create_finalized_session(client)

    # Create a 2-page PDF artwork on disk and point the session to it.
    multi_pdf = tmp_path / "multipage.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=400, height=300)
    p1.insert_text((40, 60), "Page 1 Net Weight 480g")
    p2 = doc.new_page(width=400, height=300)
    p2.insert_text((40, 60), "Page 2 Ingredients List")
    doc.save(multi_pdf)
    doc.close()

    monkeypatch.setattr(graph, "get_pdf_path", lambda _sid: multi_pdf)

    res = client.get(f"/sessions/{session_id}/export?fmt=png")
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/zip"
    assert f"briefforge-annotated-{session_id}.zip" in res.headers["content-disposition"]

    with zipfile.ZipFile(io.BytesIO(res.content)) as zf:
        names = sorted(zf.namelist())
        assert names == ["page-1.png", "page-2.png"]
        for name in names:
            assert zf.read(name).startswith(b"\x89PNG\r\n\x1a\n")


def test_concurrent_export_requests_succeed_without_corrupting_output_or_state(
    client: TestClient,
) -> None:
    session_id, _ = _create_finalized_session(client)
    state_before = dict(graph.get_state(session_id))

    def _fetch(fmt: str) -> tuple[str, int, bytes]:
        r = client.get(f"/sessions/{session_id}/export?fmt={fmt}")
        return fmt, r.status_code, r.content

    formats = ["pdf", "xlsx", "csv", "png", "pdf", "csv"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_fetch, formats))

    for fmt, status, content in results:
        assert status == 200, f"format {fmt} returned {status}"
        assert len(content) > 0
        if fmt == "pdf":
            assert content.startswith(b"%PDF-")
        elif fmt == "png":
            assert content.startswith(b"\x89PNG\r\n\x1a\n")

    assert dict(graph.get_state(session_id)) == state_before


def test_exports_consistently_embed_canonical_snapshot_final_version(
    client: TestClient,
) -> None:
    session_id, _ = _create_finalized_session(client)
    state = dict(graph.get_state(session_id))
    raw_snapshot = state["final_snapshot"]
    assert isinstance(raw_snapshot, dict)
    snapshot = dict(raw_snapshot)
    snapshot["final_version"] = 3
    # Tamper with top-level mutable final_version; exports must read strictly from final_snapshot["final_version"].
    graph.app().update_state(  # pyright: ignore[reportPrivateUsage]
        graph._cfg(session_id),  # pyright: ignore[reportPrivateUsage]
        {"final_version": 99, "final_snapshot": snapshot},
    )

    # 1. PDF: header, text, and PDF document metadata title
    res_pdf = client.get(f"/sessions/{session_id}/export?fmt=pdf")
    assert res_pdf.status_code == 200
    assert res_pdf.headers.get("x-briefforge-final-version") == "3"
    with pymupdf.open(stream=res_pdf.content, filetype="pdf") as doc:
        assert "v3" in (doc.metadata or {}).get("title", "")
        pdf_text = "\n".join(str(doc[i].get_text()) for i in range(doc.page_count))
    assert "Version: v3" in pdf_text
    assert "v99" not in pdf_text

    # 2. XLSX: header and workbook core properties
    res_xlsx = client.get(f"/sessions/{session_id}/export?fmt=xlsx")
    assert res_xlsx.status_code == 200
    assert res_xlsx.headers.get("x-briefforge-final-version") == "3"
    wb = load_workbook(io.BytesIO(res_xlsx.content))
    try:
        assert "v3" in (wb.properties.title or "")
        assert "v3" in (wb.properties.subject or "")
        assert "final_version=v3" in (wb.properties.description or "")
        assert "v99" not in (wb.properties.description or "")
    finally:
        wb.close()

    # 3. CSV: header and trailing BRIEF METADATA section
    res_csv = client.get(f"/sessions/{session_id}/export?fmt=csv")
    assert res_csv.status_code == 200
    assert res_csv.headers.get("x-briefforge-final-version") == "3"
    csv_rows = list(csv.reader(io.StringIO(res_csv.content.decode("utf-8-sig"))))
    meta_idx = csv_rows.index(["BRIEF METADATA"])
    assert csv_rows[meta_idx + 1] == ["Session ID", "Final Version", "Finalized At"]
    assert csv_rows[meta_idx + 2][0] == session_id
    assert csv_rows[meta_idx + 2][1] == "v3"

    # 4. PNG: header
    res_png = client.get(f"/sessions/{session_id}/export?fmt=png")
    assert res_png.status_code == 200
    assert res_png.headers.get("x-briefforge-final-version") == "3"
    assert res_png.content.startswith(b"\x89PNG\r\n\x1a\n")


@pytest.mark.parametrize(
    "bad_snapshot",
    [
        {"rows": [], "do_not_change": []},  # missing final_version
        {"final_version": 0, "rows": [], "do_not_change": []},  # non-positive final_version
        {"final_version": True, "rows": [], "do_not_change": []},  # bool final_version
        {"final_version": 1, "rows": ["not-a-dict"], "do_not_change": []},  # malformed rows
        {"final_version": 1, "rows": [], "do_not_change": ["not-a-dict"]},  # malformed dnc
    ],
)
def test_export_rejects_malformed_final_snapshot(
    client: TestClient, bad_snapshot: dict[str, object]
) -> None:
    session_id, _ = _create_finalized_session(client)
    graph.app().update_state(  # pyright: ignore[reportPrivateUsage]
        graph._cfg(session_id),  # pyright: ignore[reportPrivateUsage]
        {"final_snapshot": bad_snapshot},
    )
    res = client.get(f"/sessions/{session_id}/export?fmt=csv")
    assert res.status_code == 409
    assert "snapshot" in res.json()["detail"].lower()
