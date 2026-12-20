"""Server-side entitlements, usage metering, waitlist & idempotent webhook store (SQLite local / safe no-op Vercel)."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.commercial.plans import PlanId, get_plan

DEFAULT_COMMERCIAL_DB = Path(__file__).resolve().parents[3] / "data" / "commercial.sqlite3"


class CommercialStore:
    def __init__(self, path: Path | None = DEFAULT_COMMERCIAL_DB) -> None:
        self.path = path
        self._mem_waitlist: list[dict] = []
        self._mem_events: set[str] = set()
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as db:
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS waitlist_signups (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        email TEXT NOT NULL UNIQUE,
                        name TEXT,
                        role TEXT,
                        consent INTEGER NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS usage_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id TEXT NOT NULL,
                        metric TEXT NOT NULL,
                        units INTEGER NOT NULL,
                        period_ym TEXT NOT NULL,
                        recorded_at TEXT NOT NULL
                    )
                    """
                )
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS payment_events (
                        event_id TEXT PRIMARY KEY,
                        provider TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        subscription_id TEXT,
                        payload_sha256 TEXT NOT NULL,
                        processed_at TEXT NOT NULL
                    )
                    """
                )

    def _connect(self) -> sqlite3.Connection:
        assert self.path is not None
        return sqlite3.connect(self.path, timeout=10)

    def check_and_consume(
        self, user_id: str, plan_id: PlanId, metric: str, units: int = 1
    ) -> tuple[bool, int, int]:
        """Server-side quota enforcement. Returns (allowed, used_after, limit)."""
        plan = get_plan(plan_id)
        limit_map = {
            "research_queries": plan.monthly_research_queries,
            "report_exports": plan.monthly_report_exports,
            "watchlist_items": plan.watchlist_limit,
            "portfolios": plan.max_portfolios,
        }
        limit = limit_map.get(metric, 0)
        if self.path is None:
            return units <= limit, units, limit
        ym = datetime.now(timezone.utc).strftime("%Y-%m")
        with self._connect() as db:
            row = db.execute(
                "SELECT COALESCE(SUM(units), 0) FROM usage_events WHERE user_id=? AND metric=? AND period_ym=?",
                (user_id, metric, ym),
            ).fetchone()
            used = int(row[0]) if row else 0
            if used + units > limit:
                return False, used, limit
            db.execute(
                "INSERT INTO usage_events (user_id, metric, units, period_ym, recorded_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, metric, units, ym, datetime.now(timezone.utc).isoformat()),
            )
            return True, used + units, limit

    def save_waitlist(self, email: str, name: str | None, role: str | None, consent: bool) -> str:
        now_iso = datetime.now(timezone.utc).isoformat()
        if self.path is None:
            return "ephemeral_serverless_unpersisted"
        with self._connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO waitlist_signups (email, name, role, consent, created_at) VALUES (?, ?, ?, ?, ?)",
                (email.lower().strip(), name, role, 1 if consent else 0, now_iso),
            )
        return "stored_local_sqlite"

    def record_payment_event_once(self, event: dict, provider: str = "razorpay") -> bool:
        """Returns True if newly recorded, False if duplicate (idempotent)."""
        eid = event["event_id"]
        if self.path is None:
            if eid in self._mem_events:
                return False
            self._mem_events.add(eid)
            return True
        with self._connect() as db:
            cur = db.execute(
                "INSERT OR IGNORE INTO payment_events "
                "(event_id, provider, event_type, subscription_id, payload_sha256, processed_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    eid,
                    provider,
                    event["event_type"],
                    event.get("subscription_id"),
                    event["payload_sha256"],
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            return cur.rowcount == 1
