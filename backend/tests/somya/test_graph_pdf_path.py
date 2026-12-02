"""
WHAT THIS FILE IS FOR
  Focused tests for graph.get_pdf_path(session_id) covering sample sessions, uploaded sessions,
  and unknown session IDs against the shared isolated_db fixture.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest -> graph.get_pdf_path() -> db.get_session().

ON THE FRONTEND
  Guards the pre-analysis artwork PDF lookup used by /elements and /pages/{n}.png.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from sqlalchemy import Engine

from app import config, graph


def test_get_pdf_path_for_sample_session(isolated_db: Engine) -> None:
    _ = isolated_db
    session_id = graph.create_sample_session()

    pdf_path = graph.get_pdf_path(session_id)
    assert isinstance(pdf_path, Path)
    assert pdf_path.is_file()
    assert pdf_path.resolve() == (config.SAMPLES_DIR / "artwork.pdf").resolve()


def test_get_pdf_path_for_uploaded_session(isolated_db: Engine, tmp_path: Path) -> None:
    _ = isolated_db
    uploaded_pdf = tmp_path / "uploaded_artwork.pdf"
    shutil.copyfile(config.SAMPLES_DIR / "artwork.pdf", uploaded_pdf)

    session_id = graph.create_session(uploaded_pdf, "Change net weight from 480 g to 600 g.")

    pdf_path = graph.get_pdf_path(session_id)
    assert isinstance(pdf_path, Path)
    assert pdf_path.is_file()
    assert pdf_path.resolve() == uploaded_pdf.resolve()
    assert pdf_path.resolve() != (config.SAMPLES_DIR / "artwork.pdf").resolve()


def test_get_pdf_path_unknown_session_raises_key_error(isolated_db: Engine) -> None:
    _ = isolated_db
    with pytest.raises(KeyError):
        graph.get_pdf_path("nonexistent-session")
