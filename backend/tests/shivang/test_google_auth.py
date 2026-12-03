"""
WHAT THIS FILE IS FOR
  Tests for the decoupled Google Sign-In auth router (routes/google_auth.py) and its user store
  (auth_db.py): token verification, JWT issue / expiry, and GET /api/auth/me. Google is never called.

WHERE IT SITS IN THE WORKFLOW
  pytest (make test) -> TestClient(app) -> /api/auth/* routes -> a temporary auth.db per test.

ON THE FRONTEND
  Nothing; guards the landing page's Google Sign-In button and the dashboard's signed-in check.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from app import auth_db
from app.main import app
from app.routes import google_auth


@pytest.fixture(autouse=True)
def isolated_auth_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth_db, "AUTH_DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-google-client-id.apps.googleusercontent.com")
    monkeypatch.setenv("AUTH_JWT_SECRET", "test-secret-for-briefforge-auth-tests-32b")


def test_google_signin_and_me_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_verify(token: str, request: object, audience: str | None = None) -> dict:
        assert token == "valid-google-id-token"
        assert audience == "test-google-client-id.apps.googleusercontent.com"
        return {
            "sub": "google-sub-123",
            "email": "designer@briefforge.test",
            "email_verified": True,
            "name": "Shivang Sharma",
            "picture": "https://example.com/avatar.png",
        }

    monkeypatch.setattr(google_auth.google_id_token, "verify_oauth2_token", fake_verify)
    client = TestClient(app)

    res = client.post("/api/auth/google", json={"credential": "valid-google-id-token"})
    assert res.status_code == 200
    data = res.json()
    assert data["user"]["email"] == "designer@briefforge.test"
    assert data["user"]["name"] == "Shivang Sharma"
    token = data["token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user"]["id"] == data["user"]["id"]

    # Second login updates existing user rather than creating a duplicate.
    res2 = client.post("/api/auth/google", json={"credential": "valid-google-id-token"})
    assert res2.status_code == 200
    assert res2.json()["user"]["id"] == data["user"]["id"]

    assert client.post("/api/auth/logout").json() == {"ok": True}


def test_invalid_google_token_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_verify(token: str, request: object, audience: str | None = None) -> dict:
        raise ValueError("Invalid token")

    monkeypatch.setattr(google_auth.google_id_token, "verify_oauth2_token", fake_verify)
    client = TestClient(app)
    res = client.post("/api/auth/google", json={"credential": "bad-token"})
    assert res.status_code == 401


def test_expired_and_missing_jwt_rejected() -> None:
    user = auth_db.find_or_create_google_user("sub-exp", "exp@test.dev", "Expired User")
    expired = jwt.encode(
        {
            "sub": user["id"],
            "iat": int((datetime.now(UTC) - timedelta(hours=48)).timestamp()),
            "exp": int((datetime.now(UTC) - timedelta(hours=24)).timestamp()),
        },
        "test-secret-for-briefforge-auth-tests-32b",
        algorithm="HS256",
    )
    client = TestClient(app)
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_google_access_token_signin_and_audience_check(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeResponse:
        def __init__(self, status_code: int, payload: dict) -> None:
            self.status_code = status_code
            self._payload = payload

        def json(self) -> dict:
            return self._payload

    def fake_httpx_get(url: str, **kwargs: object) -> FakeResponse:
        if "tokeninfo" in url:
            params = kwargs.get("params") or {}
            if params == {"access_token": "wrong-aud-token"}:
                return FakeResponse(200, {"aud": "other-client-id"})
            return FakeResponse(200, {"aud": "test-google-client-id.apps.googleusercontent.com"})
        return FakeResponse(
            200,
            {
                "sub": "google-oauth-sub-999",
                "email": "oauth@briefforge.test",
                "email_verified": True,
                "name": "OAuth User",
                "picture": "https://example.com/oauth.png",
            },
        )

    monkeypatch.setattr(google_auth.httpx, "get", fake_httpx_get)
    client = TestClient(app)

    bad = client.post("/api/auth/google", json={"access_token": "wrong-aud-token"})
    assert bad.status_code == 401

    ok = client.post("/api/auth/google", json={"access_token": "valid-oauth-access-token"})
    assert ok.status_code == 200
    assert ok.json()["user"]["email"] == "oauth@briefforge.test"
