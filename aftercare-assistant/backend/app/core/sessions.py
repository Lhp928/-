"""Signed, expiring session cookies for a trusted identity integration.

This module verifies identity; it does not provide a login endpoint. Only trusted
server code may issue a cookie after authenticating its user.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from time import time

_VERSION = "v1"
_MAX_COOKIE_LENGTH = 4096
_MIN_SECRET_BYTES = 32


def _secret_bytes(secret: str | None) -> bytes | None:
    if not isinstance(secret, str):
        return None
    encoded = secret.encode("utf-8")
    return encoded if len(encoded) >= _MIN_SECRET_BYTES else None


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def issue_session_cookie(user_id: str, secret: str, *, expires_at: int) -> str:
    """Issue a cookie for an already authenticated user; expiry is UTC Unix seconds."""
    key = _secret_bytes(secret)
    if key is None:
        raise ValueError("Session secret must contain at least 32 UTF-8 bytes")
    if not isinstance(user_id, str) or not user_id.strip() or len(user_id) > 128:
        raise ValueError("Session user ID must contain 1 to 128 characters")
    if isinstance(expires_at, bool) or not isinstance(expires_at, int) or expires_at < 1:
        raise ValueError("Session expiry must be a positive Unix timestamp")
    payload = _encode(json.dumps({"sub": user_id, "exp": expires_at}, separators=(",", ":")).encode())
    signed = f"{_VERSION}.{payload}"
    signature = _encode(hmac.digest(key, signed.encode("ascii"), hashlib.sha256))
    return f"{signed}.{signature}"


def verify_session_cookie(cookie: str | None, secret: str | None, *, now: int | None = None) -> str | None:
    """Return the verified user ID, or None for any invalid/unconfigured session."""
    key = _secret_bytes(secret)
    if key is None or not isinstance(cookie, str) or not 1 <= len(cookie) <= _MAX_COOKIE_LENGTH:
        return None
    try:
        version, payload, signature = cookie.split(".")
        if version != _VERSION:
            return None
        signed = f"{version}.{payload}".encode("ascii")
        expected = hmac.digest(key, signed, hashlib.sha256)
        if not hmac.compare_digest(_decode(signature), expected):
            return None
        claims = json.loads(_decode(payload))
        if not isinstance(claims, dict) or set(claims) != {"sub", "exp"}:
            return None
        user_id, expires_at = claims["sub"], claims["exp"]
        if not isinstance(user_id, str) or not user_id.strip() or len(user_id) > 128:
            return None
        if isinstance(expires_at, bool) or not isinstance(expires_at, int):
            return None
        if expires_at <= (int(time()) if now is None else now):
            return None
        return user_id
    except (ValueError, TypeError, UnicodeError, binascii.Error):
        return None
