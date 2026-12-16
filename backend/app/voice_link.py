"""Authorization primitives for linking an authenticated phone session to a bot workspace."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from fastapi import HTTPException
from .bot_secrets import get_secret


def _secret() -> bytes:
    try:
        value = get_secret("VOICE_SESSION_AUTH_SECRET")
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail="Authenticated voice sessions are not configured") from error
    if len(value) < 32:
        raise HTTPException(status_code=503, detail="Authenticated voice sessions are not configured")
    return value.encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def verify_session_assertion(assertion: str) -> dict[str, Any]:
    """Verify the voice-platform assertion: base64url(JSON).base64url(HMAC-SHA256)."""
    try:
        body, signature = assertion.split(".", 1)
        expected = hmac.new(_secret(), body.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _unb64(signature)):
            raise ValueError("bad signature")
        payload = json.loads(_unb64(body))
        now = int(time.time())
        if (payload.get("aud") != "gridshift-voice-link" or not payload.get("sub")
                or not isinstance(payload.get("exp"), int) or payload["exp"] < now
                or payload["exp"] > now + 300):
            raise ValueError("invalid session assertion")
        return payload
    except Exception as error:
        raise HTTPException(status_code=401, detail="Invalid authenticated voice session") from error


def sign_session_assertion(subject: str, *, expires_at: int | None = None) -> str:
    """Test and integration helper for creating the trusted platform assertion."""
    payload = {"aud": "gridshift-voice-link", "sub": subject,
               "exp": expires_at if expires_at is not None else int(time.time()) + 120}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(_secret(), body.encode(), hashlib.sha256).digest()
    return f"{body}.{_b64(signature)}"


def mint_scoped_token(*, workspace_key: str, owner_identity: str, subject: str,
                      lifetime_seconds: int = 8 * 60 * 60) -> str:
    payload = {"aud": "gridshift-linked-workspace", "workspace": workspace_key,
               "owner": owner_identity, "sub": subject, "exp": int(time.time()) + lifetime_seconds}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(_secret(), body.encode(), hashlib.sha256).digest()
    return f"{body}.{_b64(signature)}"


def verify_scoped_token(token: str) -> dict[str, Any]:
    try:
        body, signature = token.split(".", 1)
        expected = hmac.new(_secret(), body.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _unb64(signature)):
            raise ValueError("bad signature")
        payload = json.loads(_unb64(body))
        if (payload.get("aud") != "gridshift-linked-workspace" or not payload.get("workspace")
                or not payload.get("owner") or not payload.get("sub")
                or not isinstance(payload.get("exp"), int) or payload["exp"] < int(time.time())):
            raise ValueError("invalid scoped token")
        return payload
    except Exception as error:
        raise HTTPException(status_code=401, detail="Invalid or expired linked voice session") from error


def claim_digest(code: str) -> str:
    return hashlib.sha256(code.strip().encode()).hexdigest()
