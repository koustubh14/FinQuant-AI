"""Supabase Auth JWT verification helper (no hand-rolled password storage)."""

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    email: str | None
    plan_id: str = "free"


def auth_status() -> dict:
    has_url = bool((os.getenv("SUPABASE_URL") or "").strip())
    has_secret = bool((os.getenv("SUPABASE_JWT_SECRET") or "").strip())
    return {
        "provider": "supabase",
        "configured": has_url and has_secret,
        "database_configured": bool((os.getenv("DATABASE_URL") or "").strip()),
        "notice": (
            "Supabase Auth configured."
            if (has_url and has_secret)
            else "Supabase Auth is not configured on this deployment. Protected account features remain disabled."
        ),
    }


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def verify_hs256_jwt(token: str, secret: str) -> AuthenticatedUser | None:
    """Verify an HS256 Supabase JWT strictly via constant-time HMAC-SHA256 & exp check."""
    parts = token.strip().split(".")
    if len(parts) != 3 or not secret:
        return None
    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64))
        if header.get("alg") != "HS256":
            return None
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64))
        exp = payload.get("exp")
        if exp is None or float(exp) <= time.time():
            return None
        sub = str(payload.get("sub") or "").strip()
        if not sub:
            return None
        return AuthenticatedUser(user_id=sub, email=payload.get("email"))
    except Exception:
        return None
