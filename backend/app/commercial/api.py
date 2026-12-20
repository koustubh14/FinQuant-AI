"""FastAPI router for /api/commercial/* (plans, entitlements, waitlist, signed Razorpay webhooks)."""

import re
from functools import lru_cache

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.commercial.auth import auth_status
from app.commercial.billing import BillingProvider, RazorpayBillingProvider, parse_razorpay_event
from app.commercial.entitlements import DEFAULT_COMMERCIAL_DB, CommercialStore
from app.commercial.plans import PLANS
from app.core.config import is_vercel_runtime

router = APIRouter(prefix="/api/commercial", tags=["commercial"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@lru_cache
def get_commercial_store() -> CommercialStore:
    return CommercialStore(None if is_vercel_runtime() else DEFAULT_COMMERCIAL_DB)


def get_billing_provider() -> BillingProvider:
    return RazorpayBillingProvider()


class WaitlistRequest(BaseModel):
    email: str = Field(min_length=5, max_length=160)
    name: str | None = Field(default=None, max_length=100)
    role: str | None = Field(default=None, max_length=80)
    consent: bool


@router.get("/plans")
def list_plans(billing: BillingProvider = Depends(get_billing_provider)):
    return {
        "plans": [p.model_dump() for p in PLANS.values()],
        "checkout_enabled": False,  # Live charges strictly disabled until regulatory & merchant gates pass
        "payment_provider": billing.provider_name,
        "provider_configured": billing.configured(),
        "price_note": "All INR prices are draft hypotheses pending customer validation.",
        "waitlist_enabled": True,
    }


@router.get("/entitlements")
def current_entitlements():
    """Return active auth & default Free-tier entitlements (never trusts client-claimed plan)."""
    return {
        "auth": auth_status(),
        "effective_plan": PLANS["free"].model_dump(),
        "note": "Server-side enforcement defaults unauthenticated visitors to the Free plan.",
    }


@router.post("/waitlist")
def join_waitlist(
    req: WaitlistRequest,
    store: CommercialStore = Depends(get_commercial_store),
):
    if not req.consent:
        raise HTTPException(status_code=400, detail="Explicit consent is required.")
    if not _EMAIL_RE.match(req.email.strip()):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    persistence = store.save_waitlist(req.email, req.name, req.role, req.consent)
    if persistence == "ephemeral_serverless_unpersisted":
        return {
            "status": "not_persisted",
            "persistence": persistence,
            "message": (
                "Thank you for your interest. No durable database is connected on this Preview deployment, "
                "so your email was NOT stored server-side."
            ),
        }
    return {
        "status": "recorded",
        "persistence": persistence,
        "message": "Recorded locally for the early-access pilot (local SQLite store).",
    }


@router.post("/webhooks/razorpay")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: str | None = Header(default=None, alias="X-Razorpay-Signature"),
    billing: BillingProvider = Depends(get_billing_provider),
    store: CommercialStore = Depends(get_commercial_store),
):
    raw_body = await request.body()
    if not billing.verify_webhook_signature(raw_body, x_razorpay_signature or ""):
        raise HTTPException(
            status_code=401, detail="Invalid or missing Razorpay webhook signature."
        )
    event = parse_razorpay_event(raw_body)
    is_new = store.record_payment_event_once(event, provider=billing.provider_name)
    return {
        "status": "processed" if is_new else "duplicate_ignored",
        "event_id": event["event_id"],
        "event_type": event["event_type"],
    }
