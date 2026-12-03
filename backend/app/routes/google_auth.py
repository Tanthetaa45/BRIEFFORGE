"""
WHAT THIS FILE IS FOR
  Decoupled Google Sign-In endpoints:
    - POST /api/auth/google  verifies the Google ID token server-side via google-auth, finds or
                             creates the user in auth_db.py, and returns a signed HS256 JWT.
    - GET  /api/auth/me      validates the Bearer JWT and returns the authenticated user profile.
    - POST /api/auth/logout  acknowledges client logout.

WHERE IT SITS IN THE WORKFLOW
  Registered additively in main.py; completely decoupled from /sessions/* routes and db.py.

ON THE FRONTEND
  Called by src/features/auth/AuthContext.tsx & GoogleSignInButton.tsx.
"""
from __future__ import annotations

import logging
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
from fastapi import APIRouter, Header, HTTPException
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from pydantic import BaseModel

from .. import auth_db

log = logging.getLogger("briefforge.auth")

router = APIRouter(prefix="/api/auth", tags=["auth"])

_EPHEMERAL_FALLBACK_SECRET = secrets.token_urlsafe(32)
_JWT_ALGORITHM = "HS256"
_TOKEN_TTL_HOURS = 24


class GoogleAuthRequest(BaseModel):
    credential: str | None = None
    access_token: str | None = None


def _jwt_secret() -> str:
    secret = os.getenv("AUTH_JWT_SECRET", "").strip()
    if secret:
        return secret
    log.warning("AUTH_JWT_SECRET is not set; using an ephemeral dev secret for this process")
    return _EPHEMERAL_FALLBACK_SECRET


def _google_client_id() -> str:
    return (
        os.getenv("GOOGLE_CLIENT_ID", "").strip()
        or os.getenv("NEXT_PUBLIC_GOOGLE_CLIENT_ID", "").strip()
    )


def verify_google_credential(credential: str) -> dict[str, Any]:
    """Verify a Google ID token server-side using Google's public certs & audience check."""
    client_id = _google_client_id()
    if not client_id:
        raise HTTPException(
            status_code=503,
            detail="Google Sign-In is not configured on the server (missing GOOGLE_CLIENT_ID).",
        )
    try:
        info = google_id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            audience=client_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired Google ID token.") from exc
    except Exception as exc:  # noqa: BLE001 — network/cert fetch errors
        log.warning("Google token verification error: %s", exc)
        raise HTTPException(status_code=502, detail="Could not verify Google token with Google.") from exc

    if not info.get("sub") or not info.get("email"):
        raise HTTPException(status_code=401, detail="Google token did not include required user claims.")
    if info.get("email_verified") is False:
        raise HTTPException(status_code=401, detail="Google email address is not verified.")
    return dict(info)


def verify_google_access_token(access_token: str) -> dict[str, Any]:
    """Verify a Google OAuth2 access token server-side via tokeninfo audience check + userinfo."""
    client_id = _google_client_id()
    if not client_id:
        raise HTTPException(
            status_code=503,
            detail="Google Sign-In is not configured on the server (missing GOOGLE_CLIENT_ID).",
        )
    try:
        tokeninfo_res = httpx.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"access_token": access_token},
            timeout=10.0,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("Google tokeninfo verification error: %s", exc)
        raise HTTPException(status_code=502, detail="Could not verify Google access token with Google.") from exc

    if tokeninfo_res.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid or expired Google access token.")

    token_meta = tokeninfo_res.json()
    aud = str(token_meta.get("aud") or "")
    azp = str(token_meta.get("azp") or "")
    if client_id not in (aud, azp):
        raise HTTPException(status_code=401, detail="Google access token audience mismatch.")

    try:
        userinfo_res = httpx.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10.0,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("Google userinfo fetch error: %s", exc)
        raise HTTPException(status_code=502, detail="Could not fetch Google user profile.") from exc

    if userinfo_res.status_code != 200:
        raise HTTPException(status_code=401, detail="Unable to read Google profile for this access token.")

    info = userinfo_res.json()
    if not info.get("sub") or not info.get("email"):
        raise HTTPException(status_code=401, detail="Google token did not include required user claims.")
    if info.get("email_verified") is False:
        raise HTTPException(status_code=401, detail="Google email address is not verified.")
    return dict(info)


def _issue_jwt(user: dict[str, Any]) -> tuple[str, str]:
    now = datetime.now(UTC)
    exp = now + timedelta(hours=_TOKEN_TTL_HOURS)
    payload = {
        "sub": user["id"],
        "email": user["email"],
        "name": user["name"],
        "picture": user.get("picture", ""),
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, _jwt_secret(), algorithm=_JWT_ALGORITHM)
    return token, exp.isoformat(timespec="seconds")


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing or malformed Authorization header.")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Empty bearer token.")
    return token


@router.post("/google")
def google_sign_in(body: GoogleAuthRequest) -> dict[str, Any]:
    """Verify a Google ID token or access token, upsert user in auth.db, and return a signed JWT + user profile."""
    credential = (body.credential or "").strip()
    access_token = (body.access_token or "").strip()
    if not credential and not access_token:
        raise HTTPException(status_code=400, detail="Missing Google credential or access token.")

    claims = verify_google_credential(credential) if credential else verify_google_access_token(access_token)
    user = auth_db.find_or_create_google_user(
        google_sub=str(claims["sub"]),
        email=str(claims["email"]),
        name=str(claims.get("name") or claims["email"].split("@")[0]),
        picture=str(claims.get("picture") or ""),
    )
    token, expires_at = _issue_jwt(user)
    return {
        "token": token,
        "expires_at": expires_at,
        "user": {
            "id": user["id"],
            "email": user["email"],
            "name": user["name"],
            "picture": user["picture"],
        },
    }


@router.get("/me")
def get_current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """Validate the Bearer JWT and return the authenticated user."""
    token = _extract_bearer_token(authorization)
    try:
        payload = jwt.decode(token, _jwt_secret(), algorithms=[_JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=401, detail="Session token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid session token.") from exc

    user_id = str(payload.get("sub") or "")
    user = auth_db.get_user_by_id(user_id) if user_id else None
    if user is None:
        raise HTTPException(status_code=401, detail="Authenticated user record not found.")

    return {
        "user": {
            "id": user["id"],
            "email": user["email"],
            "name": user["name"],
            "picture": user["picture"],
        }
    }


@router.post("/logout")
def logout() -> dict[str, bool]:
    """Stateless logout endpoint so the client can cleanly signal sign-out."""
    return {"ok": True}
