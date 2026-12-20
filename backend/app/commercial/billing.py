"""BillingProvider abstraction & Razorpay webhook signature verification (TEST MODE ONLY)."""

import hashlib
import hmac
import json
import os
from abc import ABC, abstractmethod
from datetime import datetime, timezone

from app.commercial.plans import PlanId, get_plan


class BillingProvider(ABC):
    provider_name: str

    @abstractmethod
    def configured(self) -> bool: ...

    @abstractmethod
    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool: ...

    @abstractmethod
    def server_side_amount_paise(self, plan_id: PlanId, cycle: str) -> int: ...


class RazorpayBillingProvider(BillingProvider):
    """Razorpay Subscriptions adapter. Never trusts browser amounts; live charges disabled by default."""

    provider_name = "razorpay"

    def __init__(self, webhook_secret: str | None = None) -> None:
        self._key_id = (os.getenv("RAZORPAY_KEY_ID") or "").strip()
        self._key_secret = (os.getenv("RAZORPAY_KEY_SECRET") or "").strip()
        self._webhook_secret = (
            webhook_secret
            if webhook_secret is not None
            else (os.getenv("RAZORPAY_WEBHOOK_SECRET") or "")
        ).strip()

    def configured(self) -> bool:
        return bool(self._key_id and self._key_secret and self._webhook_secret)

    def server_side_amount_paise(self, plan_id: PlanId, cycle: str) -> int:
        plan = get_plan(plan_id)
        inr = plan.price_annual_inr if cycle == "annual" else plan.price_monthly_inr
        return int(inr) * 100

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        if not self._webhook_secret or not signature:
            return False
        expected = hmac.new(
            self._webhook_secret.encode("utf-8"), raw_body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature.strip())


def parse_razorpay_event(raw_body: bytes) -> dict:
    payload = json.loads(raw_body.decode("utf-8"))
    event_id = str(payload.get("id") or payload.get("event_id") or "").strip()
    if not event_id:
        event_id = hashlib.sha256(raw_body).hexdigest()[:32]
    event_type = str(payload.get("event") or "unknown")
    sub_entity = (payload.get("payload") or {}).get("subscription", {}).get("entity") or {}
    return {
        "event_id": event_id,
        "event_type": event_type,
        "subscription_id": sub_entity.get("id"),
        "subscription_status": sub_entity.get("status"),
        "payload_sha256": hashlib.sha256(raw_body).hexdigest(),
        "received_at": datetime.now(timezone.utc).isoformat(),
    }
