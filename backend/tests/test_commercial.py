"""Tests for commercial plans, server-side quotas, JWT auth, waitlist & Razorpay webhooks."""

import base64
import hashlib
import hmac
import json
import time
from pathlib import Path

from app.commercial.api import get_billing_provider, get_commercial_store
from app.commercial.auth import verify_hs256_jwt
from app.commercial.billing import RazorpayBillingProvider
from app.commercial.entitlements import CommercialStore
from app.main import app
from fastapi.testclient import TestClient


def _make_hs256_jwt(payload: dict, secret: str) -> str:
    def enc(d: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    h = enc({"alg": "HS256", "typ": "JWT"})
    p = enc(payload)
    sig = hmac.new(secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest()
    s = base64.urlsafe_b64encode(sig).rstrip(b"=").decode()
    return f"{h}.{p}.{s}"


def test_plans_and_server_side_quota_enforcement(tmp_path: Path):
    store = CommercialStore(tmp_path / "comm.sqlite3")
    c = TestClient(app)
    rp = c.get("/api/commercial/plans")
    assert rp.status_code == 200
    assert rp.json()["checkout_enabled"] is False
    assert {p["id"] for p in rp.json()["plans"]} == {"free", "pro", "team"}

    # Free plan caps report_exports at 2/month; direct calls cannot bypass
    assert store.check_and_consume("u1", "free", "report_exports", 1) == (True, 1, 2)
    assert store.check_and_consume("u1", "free", "report_exports", 1) == (True, 2, 2)
    assert store.check_and_consume("u1", "free", "report_exports", 1) == (False, 2, 2)
    # Per-user isolation: u2 still has full quota
    assert store.check_and_consume("u2", "free", "report_exports", 1) == (True, 1, 2)


def test_waitlist_validation_and_honest_persistence(tmp_path: Path):
    store = CommercialStore(tmp_path / "comm.sqlite3")
    app.dependency_overrides[get_commercial_store] = lambda: store
    try:
        c = TestClient(app)
        assert (
            c.post(
                "/api/commercial/waitlist", json={"email": "a@b.com", "consent": False}
            ).status_code
            == 400
        )
        assert (
            c.post(
                "/api/commercial/waitlist", json={"email": "not-an-email", "consent": True}
            ).status_code
            == 400
        )
        ok = c.post(
            "/api/commercial/waitlist",
            json={"email": "analyst@desk.in", "role": "Analyst", "consent": True},
        )
        assert ok.status_code == 200
        assert ok.json()["persistence"] == "stored_local_sqlite"
    finally:
        app.dependency_overrides.clear()

    # Ephemeral Vercel mode reports not_persisted honestly
    app.dependency_overrides[get_commercial_store] = lambda: CommercialStore(None)
    try:
        c = TestClient(app)
        r = c.post("/api/commercial/waitlist", json={"email": "analyst@desk.in", "consent": True})
        assert r.status_code == 200
        assert r.json()["status"] == "not_persisted"
    finally:
        app.dependency_overrides.clear()


def test_razorpay_webhook_signature_and_idempotency(tmp_path: Path):
    secret = "whsec_test_fixture_123"
    billing = RazorpayBillingProvider(webhook_secret=secret)
    store = CommercialStore(tmp_path / "comm.sqlite3")
    assert billing.server_side_amount_paise("pro", "monthly") == 99900
    assert billing.server_side_amount_paise("pro", "annual") == 999000

    payload = json.dumps(
        {
            "id": "evt_001",
            "event": "subscription.activated",
            "payload": {"subscription": {"entity": {"id": "sub_1", "status": "active"}}},
        }
    ).encode("utf-8")
    good_sig = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()

    app.dependency_overrides[get_billing_provider] = lambda: billing
    app.dependency_overrides[get_commercial_store] = lambda: store
    try:
        c = TestClient(app)
        assert c.post("/api/commercial/webhooks/razorpay", content=payload).status_code == 401
        assert (
            c.post(
                "/api/commercial/webhooks/razorpay",
                content=payload,
                headers={"X-Razorpay-Signature": "bad"},
            ).status_code
            == 401
        )
        r1 = c.post(
            "/api/commercial/webhooks/razorpay",
            content=payload,
            headers={"X-Razorpay-Signature": good_sig},
        )
        assert r1.status_code == 200 and r1.json()["status"] == "processed"
        r2 = c.post(
            "/api/commercial/webhooks/razorpay",
            content=payload,
            headers={"X-Razorpay-Signature": good_sig},
        )
        assert r2.status_code == 200 and r2.json()["status"] == "duplicate_ignored"
    finally:
        app.dependency_overrides.clear()


def test_supabase_hs256_jwt_verification():
    sec = "test-jwt-secret"
    valid_tok = _make_hs256_jwt(
        {"sub": "usr-1", "email": "u@finquant.in", "exp": time.time() + 60}, sec
    )
    exp_tok = _make_hs256_jwt({"sub": "usr-1", "exp": time.time() - 60}, sec)
    user = verify_hs256_jwt(valid_tok, sec)
    assert user is not None and user.user_id == "usr-1"
    assert verify_hs256_jwt(valid_tok, "wrong-secret") is None
    assert verify_hs256_jwt(exp_tok, sec) is None
