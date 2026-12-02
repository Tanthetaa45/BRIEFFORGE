"""
WHAT THIS FILE IS FOR
  HTTP API tests for artwork endpoints in backend/app/routes/sessions.py
  (GET /sessions/{id}/elements), using FastAPI TestClient against the real
  graph/SQLite/extractor stack with isolated temp directories.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest -> TestClient(app) -> routes/sessions.py -> graph.py + pipeline/extract.py.

ON THE FRONTEND
  Guards the artwork element & page-dimension payloads used to render bounding-box overlays.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app import config, graph
from app.main import app
from app.pipeline import extract as extract_mod


@pytest.fixture
def sessions_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    target = tmp_path / "sessions"
    target.mkdir()
    monkeypatch.setattr(config, "SESSIONS_DIR", target)
    return target


@pytest.fixture
def cache_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    target = tmp_path / "cache"
    target.mkdir()
    monkeypatch.setattr(config, "CACHE_DIR", target)
    monkeypatch.setattr(extract_mod, "CACHE_DIR", target)
    return target


@pytest.fixture
def client(isolated_db: Engine, sessions_dir: Path, cache_dir: Path) -> TestClient:
    _ = isolated_db, sessions_dir, cache_dir
    return TestClient(app)


def _sample_pdf_bytes() -> bytes:
    return (config.SAMPLES_DIR / "artwork.pdf").read_bytes()


def _assert_elements_payload(body: dict[str, Any]) -> None:
    assert set(body.keys()) == {"elements", "page_sizes", "warnings"}
    assert isinstance(body["elements"], list) and len(body["elements"]) > 0
    assert isinstance(body["page_sizes"], list) and len(body["page_sizes"]) >= 1
    assert isinstance(body["warnings"], list)

    page_w = body["page_sizes"][0]["width"]
    page_h = body["page_sizes"][0]["height"]
    assert page_w > 100 and page_h > 100

    first = body["elements"][0]
    for field in ("id", "page", "panel", "kind", "text", "bbox"):
        assert field in first
    bbox = first["bbox"]
    assert set(bbox.keys()) == {"x0", "y0", "x1", "y1"}
    # Coordinates remain in PDF points (top-left origin), within page bounds.
    assert -2 <= bbox["x0"] < bbox["x1"] <= page_w + 2
    assert -2 <= bbox["y0"] < bbox["y1"] <= page_h + 2


def test_elements_sample_session_before_analysis(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res = client.get(f"/sessions/{session_id}/elements")
    assert res.status_code == 200
    body = res.json()
    _assert_elements_payload(body)

    # GET /elements must not mutate graph state.
    state = graph.get_state(session_id)
    assert state.get("status") == "analyzing"
    assert "elements" not in state


def test_elements_uploaded_session_before_analysis(client: TestClient) -> None:
    session_id = client.post(
        "/sessions",
        files={"artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf")},
        data={"email": "Change net weight from 480 g to 600 g."},
    ).json()["session_id"]

    res = client.get(f"/sessions/{session_id}/elements")
    assert res.status_code == 200
    _assert_elements_payload(res.json())


def test_elements_after_analysis_reuses_graph_state(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    llm_dir = tmp_path / "llm_cache"
    llm_dir.mkdir()
    monkeypatch.setattr(config, "LLM_CACHE_DIR", llm_dir)
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)

    session_id = client.post("/sessions/sample").json()["session_id"]
    events = list(graph.stream_events(session_id))
    assert events[-1]["stage"] == "needs_input"

    # Once analysis has populated state, /elements must reuse it without re-running extract().
    def _should_not_run(*_args: object, **_kwargs: object) -> dict[str, Any]:
        raise AssertionError("extract() should not be called when graph state already has elements")

    monkeypatch.setattr("app.routes.sessions.extract", _should_not_run)

    res = client.get(f"/sessions/{session_id}/elements")
    assert res.status_code == 200
    body = res.json()
    _assert_elements_payload(body)
    assert body["elements"] == graph.get_state(session_id).get("elements")


def test_elements_unknown_session_returns_404(client: TestClient) -> None:
    res = client.get("/sessions/unknown-id/elements")
    assert res.status_code == 404
    assert res.json() == {"detail": "Session 'unknown-id' not found."}


def test_elements_missing_pdf_returns_500_without_leaking_path(client: TestClient) -> None:
    session_id = client.post(
        "/sessions",
        files={"artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf")},
        data={"email": "Change net weight."},
    ).json()["session_id"]

    pdf_path = graph.get_pdf_path(session_id)
    pdf_path.unlink()

    res = client.get(f"/sessions/{session_id}/elements")
    assert res.status_code == 500
    detail = res.json()["detail"]
    assert isinstance(detail, str) and detail
    assert str(pdf_path) not in detail
    assert str(pdf_path.parent) not in detail
    assert "Traceback" not in detail


def test_elements_repeated_calls_reuse_extraction_cache(
    client: TestClient, cache_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    # First call populates cache_dir/<hash>/extraction-v<EXTRACTOR_VERSION>.json.
    res1 = client.get(f"/sessions/{session_id}/elements")
    assert res1.status_code == 200
    cached_files = list(cache_dir.glob(f"*/extraction-v{extract_mod.EXTRACTOR_VERSION}.json"))
    assert len(cached_files) == 1

    # Second call should serve from the versioned extraction cache without reopening the PDF.
    def _no_reopen(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("pymupdf.open should not be called on cache hit")

    monkeypatch.setattr(pymupdf, "open", _no_reopen)

    res2 = client.get(f"/sessions/{session_id}/elements")
    assert res2.status_code == 200
    assert res2.json() == res1.json()


# ---------------------------------------------------------------- GET /sessions/{id}/pages/{n}.png
_PNG_SIG = b"\x89PNG\r\n\x1a\n"


def test_render_page_sample_session_default_dpi(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res = client.get(f"/sessions/{session_id}/pages/1.png")
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/png"
    assert "page-1.png" in res.headers.get("content-disposition", "")
    assert res.content.startswith(_PNG_SIG)
    assert len(res.content) > 10_000


def test_render_page_uploaded_session_and_custom_dpi(client: TestClient) -> None:
    session_id = client.post(
        "/sessions",
        files={"artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf")},
        data={"email": "Change net weight from 480 g to 600 g."},
    ).json()["session_id"]

    res_low = client.get(f"/sessions/{session_id}/pages/1.png?dpi=72")
    res_high = client.get(f"/sessions/{session_id}/pages/1.png?dpi=150")
    assert res_low.status_code == 200
    assert res_high.status_code == 200
    assert res_low.content.startswith(_PNG_SIG)
    assert res_high.content.startswith(_PNG_SIG)
    assert len(res_low.content) < len(res_high.content)


@pytest.mark.parametrize("bad_page", [0, -1])
def test_render_page_non_positive_page_returns_422(client: TestClient, bad_page: int) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res = client.get(f"/sessions/{session_id}/pages/{bad_page}.png")
    assert res.status_code == 422


def test_render_page_above_page_count_returns_404(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res = client.get(f"/sessions/{session_id}/pages/2.png")
    assert res.status_code == 404
    assert res.json() == {"detail": "Page 2 not found."}


@pytest.mark.parametrize("bad_dpi", [10, 35, 301, 5000])
def test_render_page_out_of_range_dpi_returns_422(client: TestClient, bad_dpi: int) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res = client.get(f"/sessions/{session_id}/pages/1.png?dpi={bad_dpi}")
    assert res.status_code == 422


def test_render_page_unknown_session_returns_404(client: TestClient) -> None:
    res = client.get("/sessions/unknown-id/pages/1.png")
    assert res.status_code == 404
    assert res.json() == {"detail": "Session 'unknown-id' not found."}


def test_render_page_missing_pdf_returns_500_without_leaking_path(client: TestClient) -> None:
    session_id = client.post(
        "/sessions",
        files={"artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf")},
        data={"email": "Change net weight."},
    ).json()["session_id"]

    pdf_path = graph.get_pdf_path(session_id)
    pdf_path.unlink()

    res = client.get(f"/sessions/{session_id}/pages/1.png")
    assert res.status_code == 500
    detail = res.json()["detail"]
    assert str(pdf_path) not in detail
    assert str(pdf_path.parent) not in detail
    assert "Traceback" not in detail


def test_render_page_reuses_png_cache(
    client: TestClient, cache_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res1 = client.get(f"/sessions/{session_id}/pages/1.png?dpi=72")
    assert res1.status_code == 200
    assert len(list(cache_dir.glob("*/page1_72.png"))) == 1

    def _no_reopen(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("pymupdf.open should not be called on PNG cache hit")

    monkeypatch.setattr(pymupdf, "open", _no_reopen)

    res2 = client.get(f"/sessions/{session_id}/pages/1.png?dpi=72")
    assert res2.status_code == 200
    assert res2.content == res1.content
