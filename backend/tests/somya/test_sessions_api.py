"""
WHAT THIS FILE IS FOR
  HTTP API tests for backend/app/routes/sessions.py, exercising the real FastAPI app and
  LangGraph / SQLite session integration against the shared isolated_db fixture.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest -> FastAPI TestClient(app) -> routes/sessions.py -> graph.py -> db.py.

ON THE FRONTEND
  Guards the session-creation endpoints used in Step 1 ("Try with the Dancing Fish sample").
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app import config, db, graph
from app.main import app


@pytest.fixture
def sessions_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolated upload directory so tests never write to data/sessions/."""
    target = tmp_path / "sessions"
    target.mkdir()
    monkeypatch.setattr(config, "SESSIONS_DIR", target)
    return target


@pytest.fixture
def client(isolated_db: Engine, sessions_dir: Path) -> TestClient:
    """FastAPI TestClient backed by a clean SQLite database and upload directory per test."""
    _ = isolated_db, sessions_dir
    return TestClient(app)


def _sample_pdf_bytes() -> bytes:
    return (config.SAMPLES_DIR / "artwork.pdf").read_bytes()


def _sample_sheet_bytes() -> bytes:
    return (config.SAMPLES_DIR / "content_sheet.xlsx").read_bytes()


def _sample_fingerprints() -> dict[str, tuple[str, int]]:
    """Return {filename: (sha256, size)} for all files under config.SAMPLES_DIR."""
    out: dict[str, tuple[str, int]] = {}
    for p in sorted(config.SAMPLES_DIR.iterdir()):
        if p.is_file():
            raw = p.read_bytes()
            out[p.name] = (hashlib.sha256(raw).hexdigest(), len(raw))
    return out


def test_create_sample_session_succeeds(client: TestClient) -> None:
    before = _sample_fingerprints()

    res = client.post("/sessions/sample")
    assert res.status_code == 200
    body = res.json()
    assert set(body.keys()) == {"session_id"}
    session_id = body["session_id"]
    assert isinstance(session_id, str) and len(session_id) > 0

    state = graph.get_state(session_id)
    assert state["session_id"] == session_id
    assert state.get("status") == "analyzing"
    assert state.get("final_version") == 0

    # Sample files must remain untouched.
    assert _sample_fingerprints() == before


def test_create_sample_session_produces_distinct_ids(client: TestClient) -> None:
    res1 = client.post("/sessions/sample")
    res2 = client.post("/sessions/sample")

    assert res1.status_code == 200
    assert res2.status_code == 200

    sid1 = res1.json()["session_id"]
    sid2 = res2.json()["session_id"]
    assert sid1 != sid2
    assert graph.get_state(sid1).get("status") == "analyzing"
    assert graph.get_state(sid2).get("status") == "analyzing"


def test_create_sample_session_missing_files_returns_controlled_error(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty_dir = tmp_path / "missing_samples"
    empty_dir.mkdir()
    monkeypatch.setattr(config, "SAMPLES_DIR", empty_dir)

    res = client.post("/sessions/sample")
    assert res.status_code == 500
    body = res.json()
    assert "detail" in body
    assert isinstance(body["detail"], str) and body["detail"]
    # Must not leak internal filesystem paths or stack traces.
    assert str(empty_dir) not in body["detail"]
    assert "Traceback" not in body["detail"]


# ---------------------------------------------------------------- POST /sessions
def test_upload_session_pdf_only_succeeds(client: TestClient, sessions_dir: Path) -> None:
    pdf_bytes = _sample_pdf_bytes()
    email_text = "Please change net weight from 480 g to 600 g."

    res = client.post(
        "/sessions",
        files={"artwork": ("../../evil-name.pdf", pdf_bytes, "application/pdf")},
        data={"email": f"  {email_text}  "},
    )
    assert res.status_code == 200
    body = res.json()
    assert set(body.keys()) == {"session_id"}
    session_id = body["session_id"]
    assert isinstance(session_id, str) and len(session_id) > 0

    state = graph.get_state(session_id)
    assert state["session_id"] == session_id
    assert state.get("status") == "analyzing"

    row = db.get_session(session_id)
    assert row["email_text"] == email_text
    assert row["sheet_path"] is None
    assert row["is_sample"] is False

    saved_pdf = Path(row["pdf_path"])
    assert saved_pdf.is_file()
    assert saved_pdf.name == "artwork.pdf"
    assert saved_pdf.parent.parent == sessions_dir.resolve()
    assert saved_pdf.read_bytes() == pdf_bytes


def test_upload_session_with_optional_sheet_succeeds(client: TestClient, sessions_dir: Path) -> None:
    pdf_bytes = _sample_pdf_bytes()
    sheet_bytes = _sample_sheet_bytes()

    res = client.post(
        "/sessions",
        files={
            "artwork": ("pack.pdf", pdf_bytes, "application/pdf"),
            "sheet": ("../sheet.xlsx", sheet_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
        data={"email": "Update recipe ingredients."},
    )
    assert res.status_code == 200
    session_id = res.json()["session_id"]

    row = db.get_session(session_id)
    assert row["sheet_path"] is not None
    saved_sheet = Path(row["sheet_path"])
    assert saved_sheet.is_file()
    assert saved_sheet.name == "content_sheet.xlsx"
    assert saved_sheet.parent.parent == sessions_dir.resolve()
    assert saved_sheet.read_bytes() == sheet_bytes


@pytest.mark.parametrize(
    "bad_pdf",
    [
        b"",
        b"not a pdf at all",
        b"%PDF-1.4 corrupted garbage without valid xref or pages",
    ],
    ids=["empty", "non_pdf", "malformed_pdf"],
)
def test_upload_session_rejects_invalid_pdf(client: TestClient, sessions_dir: Path, bad_pdf: bytes) -> None:
    res = client.post(
        "/sessions",
        files={"artwork": ("bad.pdf", bad_pdf, "application/pdf")},
        data={"email": "Change net weight to 600 g."},
    )
    assert res.status_code == 400
    assert res.json().get("detail")
    assert list(sessions_dir.iterdir()) == []


def test_upload_session_rejects_whitespace_email(client: TestClient, sessions_dir: Path) -> None:
    res = client.post(
        "/sessions",
        files={"artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf")},
        data={"email": "   \n\t  "},
    )
    assert res.status_code == 400
    assert res.json().get("detail")
    assert list(sessions_dir.iterdir()) == []


def test_upload_session_missing_required_fields_returns_422(client: TestClient, sessions_dir: Path) -> None:
    res_no_email = client.post(
        "/sessions",
        files={"artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf")},
    )
    assert res_no_email.status_code == 422

    res_no_artwork = client.post(
        "/sessions",
        data={"email": "Change net weight."},
    )
    assert res_no_artwork.status_code == 422
    assert list(sessions_dir.iterdir()) == []


def test_upload_session_rejects_empty_optional_sheet(client: TestClient, sessions_dir: Path) -> None:
    res = client.post(
        "/sessions",
        files={
            "artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf"),
            "sheet": ("empty.xlsx", b"", "application/octet-stream"),
        },
        data={"email": "Change net weight."},
    )
    assert res.status_code == 400
    assert res.json().get("detail")
    assert list(sessions_dir.iterdir()) == []


def test_upload_session_cleans_up_files_on_graph_failure(
    client: TestClient, sessions_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _boom(*_args: object, **_kwargs: object) -> str:
        raise RuntimeError(f"db failure at {sessions_dir}")

    monkeypatch.setattr(graph, "create_session", _boom)

    res = client.post(
        "/sessions",
        files={"artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf")},
        data={"email": "Change net weight."},
    )
    assert res.status_code == 500
    detail = res.json()["detail"]
    assert str(sessions_dir) not in detail
    assert "Traceback" not in detail
    assert list(sessions_dir.iterdir()) == []


def test_two_uploads_create_distinct_independent_sessions(client: TestClient) -> None:
    pdf_bytes = _sample_pdf_bytes()

    res1 = client.post(
        "/sessions",
        files={"artwork": ("a.pdf", pdf_bytes, "application/pdf")},
        data={"email": "First request"},
    )
    res2 = client.post(
        "/sessions",
        files={"artwork": ("b.pdf", pdf_bytes, "application/pdf")},
        data={"email": "Second request"},
    )
    assert res1.status_code == 200
    assert res2.status_code == 200

    sid1, sid2 = res1.json()["session_id"], res2.json()["session_id"]
    assert sid1 != sid2

    row1 = db.get_session(sid1)
    row2 = db.get_session(sid2)
    assert row1["email_text"] == "First request"
    assert row2["email_text"] == "Second request"
    assert row1["pdf_path"] != row2["pdf_path"]


# ---------------------------------------------------------------- GET /sessions/{id}/state
def test_get_state_immediately_after_sample_creation(client: TestClient) -> None:
    session_id = client.post("/sessions/sample").json()["session_id"]

    res = client.get(f"/sessions/{session_id}/state")
    assert res.status_code == 200
    body = res.json()
    assert body["session_id"] == session_id
    assert body["status"] == "analyzing"
    assert body["final_version"] == 0
    assert "pdf_path" not in body
    assert "sheet_path" not in body


def test_get_state_immediately_after_upload_creation(client: TestClient) -> None:
    session_id = client.post(
        "/sessions",
        files={"artwork": ("pack.pdf", _sample_pdf_bytes(), "application/pdf")},
        data={"email": "Change net weight from 480 g to 600 g."},
    ).json()["session_id"]

    res = client.get(f"/sessions/{session_id}/state")
    assert res.status_code == 200
    body = res.json()
    assert body["session_id"] == session_id
    assert body["status"] == "analyzing"
    assert body["final_version"] == 0
    assert "pdf_path" not in body
    assert "sheet_path" not in body


def test_get_state_unknown_session_returns_404(client: TestClient) -> None:
    res = client.get("/sessions/doesnotexist/state")
    assert res.status_code == 404
    assert res.json() == {"detail": "Session 'doesnotexist' not found."}


def test_get_state_after_analysis_sanitizes_paths_without_mutating_graph(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Run the real graph offline with an empty LLM cache (same convention as test_graph.py).
    llm_dir = tmp_path / "llm_cache"
    llm_dir.mkdir()
    monkeypatch.setattr(config, "LLM_CACHE_DIR", llm_dir)
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)

    session_id = client.post("/sessions/sample").json()["session_id"]
    events = list(graph.stream_events(session_id))
    assert events[-1]["stage"] == "needs_input"

    # Graph state contains internal paths before the HTTP call.
    raw_before = graph.get_state(session_id)
    assert "pdf_path" in raw_before
    assert "sheet_path" in raw_before

    res = client.get(f"/sessions/{session_id}/state")
    assert res.status_code == 200
    body = res.json()

    assert body["session_id"] == session_id
    assert body["status"] == "needs_input"
    assert body["final_version"] == 0
    assert "pdf_path" not in body
    assert "sheet_path" not in body
    assert len(body["elements"]) > 0
    assert len(body["changes"]) == 5
    assert len(body["questions"]) == 5
    assert len(body["conflicts"]) >= 1
    assert isinstance(body["page_sizes"], list) and len(body["page_sizes"]) == 1

    # Underlying graph state must not have been mutated by sanitization.
    raw_after = graph.get_state(session_id)
    assert raw_after["pdf_path"] == raw_before["pdf_path"]
    assert raw_after["sheet_path"] == raw_before["sheet_path"]
