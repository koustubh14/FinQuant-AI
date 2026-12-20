"""Persistent SQLite financial fact store + portable JSON snapshot with dedup & audit history."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.financial.schemas import FactReviewRecord, FactReviewRequest, FinancialFact, ReviewStatus

DEFAULT_SNAPSHOT_PATH = Path(__file__).resolve().parent / "data" / "facts_snapshot.json"
DEFAULT_SQLITE_PATH = Path(__file__).resolve().parents[3] / "data" / "financial_facts.sqlite3"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _semantic_key(fact: FinancialFact) -> str:
    return "|".join(
        [
            fact.company_id,
            fact.normalized_metric,
            fact.financial_year,
            fact.fiscal_quarter or "FY",
            fact.consolidated_or_standalone,
            fact.currency,
            fact.accounting_standard,
        ]
    )


class FinancialFactStore:
    """SQLite-backed versioned financial fact repository with snapshot export/load."""

    def __init__(
        self,
        sqlite_path: Path | None = None,
        snapshot_path: Path = DEFAULT_SNAPSHOT_PATH,
    ):
        self.sqlite_path = sqlite_path
        self.snapshot_path = snapshot_path
        self._memory_facts: list[FinancialFact] = []
        if self.sqlite_path is not None:
            self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_db()

    def _connect(self) -> sqlite3.Connection:
        assert self.sqlite_path is not None
        return sqlite3.connect(self.sqlite_path, timeout=10)

    def _init_db(self) -> None:
        with self._connect() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS financial_facts (
                    fact_id TEXT PRIMARY KEY,
                    semantic_key TEXT NOT NULL,
                    company_id TEXT NOT NULL,
                    ticker TEXT NOT NULL,
                    normalized_metric TEXT NOT NULL,
                    statement_type TEXT NOT NULL,
                    financial_year TEXT NOT NULL,
                    fiscal_quarter TEXT,
                    basis TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    source_checksum TEXT,
                    version INTEGER NOT NULL DEFAULT 1,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS fact_audit_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fact_id TEXT NOT NULL,
                    semantic_key TEXT NOT NULL,
                    action TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    source_document_id TEXT NOT NULL,
                    source_checksum TEXT,
                    raw_value TEXT NOT NULL,
                    note TEXT,
                    recorded_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_facts_ticker_fy ON financial_facts(ticker, financial_year, is_active)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_facts_semantic ON financial_facts(semantic_key, is_active)"
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS fact_human_reviews (
                    review_id TEXT PRIMARY KEY,
                    fact_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resulting_status TEXT NOT NULL,
                    reviewer_id TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    original_raw_value TEXT NOT NULL,
                    original_metric TEXT NOT NULL,
                    corrected_raw_value TEXT,
                    corrected_metric TEXT,
                    source_page_checked INTEGER,
                    reviewed_at TEXT NOT NULL
                )
                """
            )
            db.execute("CREATE INDEX IF NOT EXISTS idx_reviews_fact ON fact_human_reviews(fact_id)")

    def upsert_facts(self, facts: list[FinancialFact]) -> dict[str, int]:
        """Incremental upsert with SHA-256 deduplication, restatement versioning, and audit log."""
        counts = {"inserted": 0, "skipped_duplicate": 0, "versioned_restatement": 0}
        if self.sqlite_path is None:
            by_key = {_semantic_key(f): f for f in self._memory_facts}
            for fact in facts:
                skey = _semantic_key(fact)
                existing = by_key.get(skey)
                if (
                    existing
                    and existing.raw_value == fact.raw_value
                    and existing.source_checksum == fact.source_checksum
                ):
                    counts["skipped_duplicate"] += 1
                    continue
                if existing:
                    fact.version = existing.version + 1
                    fact.restatement_status = "restated"
                    counts["versioned_restatement"] += 1
                else:
                    counts["inserted"] += 1
                by_key[skey] = fact
            self._memory_facts = list(by_key.values())
            return counts

        now = _now()
        with self._connect() as db:
            for fact in facts:
                skey = _semantic_key(fact)
                row = db.execute(
                    "SELECT fact_id, version, source_checksum, payload FROM financial_facts "
                    "WHERE semantic_key = ? AND is_active = 1 ORDER BY version DESC LIMIT 1",
                    (skey,),
                ).fetchone()
                if row:
                    old_id, old_ver, old_checksum, old_payload = row
                    old_obj = json.loads(old_payload)
                    if (
                        old_obj.get("raw_value") == fact.raw_value
                        and old_checksum == fact.source_checksum
                        and old_obj.get("document_id") == fact.document_id
                    ):
                        counts["skipped_duplicate"] += 1
                        continue
                    # Mark prior record inactive and record new version (restatement / newer filing)
                    new_ver = old_ver + 1
                    db.execute(
                        "UPDATE financial_facts SET is_active = 0 WHERE fact_id = ?", (old_id,)
                    )
                    fact = fact.model_copy(
                        update={
                            "version": new_ver,
                            "restatement_status": (
                                "restated"
                                if old_obj.get("raw_value") != fact.raw_value
                                else fact.restatement_status
                            ),
                        }
                    )
                    action = "version_superseded"
                    counts["versioned_restatement"] += 1
                else:
                    action = "inserted"
                    counts["inserted"] += 1

                # Handle exact primary key collision cleanly
                db.execute(
                    """
                    INSERT OR REPLACE INTO financial_facts
                    (fact_id, semantic_key, company_id, ticker, normalized_metric, statement_type,
                     financial_year, fiscal_quarter, basis, currency, source_checksum, version,
                     is_active, payload, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        fact.fact_id,
                        skey,
                        fact.company_id,
                        fact.ticker,
                        fact.normalized_metric,
                        fact.statement_type,
                        fact.financial_year,
                        fact.fiscal_quarter,
                        fact.consolidated_or_standalone,
                        fact.currency,
                        fact.source_checksum,
                        fact.version,
                        fact.model_dump_json(),
                        now,
                    ),
                )
                db.execute(
                    """
                    INSERT INTO fact_audit_history
                    (fact_id, semantic_key, action, version, source_document_id, source_checksum, raw_value, note, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        fact.fact_id,
                        skey,
                        action,
                        fact.version,
                        fact.document_id,
                        fact.source_checksum,
                        fact.raw_value,
                        fact.notes,
                        now,
                    ),
                )
        return counts

    def load_snapshot(self) -> list[FinancialFact]:
        if not self.snapshot_path.exists():
            return []
        raw = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
        facts = [FinancialFact.model_validate(item) for item in raw]
        self._memory_facts = facts
        return facts

    def save_snapshot(self, facts: list[FinancialFact]) -> Path:
        self.snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [
            f.model_dump(mode="json")
            for f in sorted(
                facts,
                key=lambda x: (
                    x.ticker,
                    x.financial_year,
                    x.statement_type,
                    x.normalized_metric,
                    x.fiscal_quarter or "",
                ),
            )
        ]
        self.snapshot_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return self.snapshot_path

    def all_facts(self, *, active_only: bool = True) -> list[FinancialFact]:
        if self.sqlite_path is None or not self.sqlite_path.exists():
            if not self._memory_facts and self.snapshot_path.exists():
                self.load_snapshot()
            return list(self._memory_facts)
        sql = "SELECT payload FROM financial_facts" + (
            " WHERE is_active = 1" if active_only else ""
        )
        with self._connect() as db:
            rows = db.execute(sql).fetchall()
        if not rows and self.snapshot_path.exists():
            facts = self.load_snapshot()
        else:
            facts = [FinancialFact.model_validate_json(r[0]) for r in rows]
        return self._overlay_latest_reviews(facts)

    def _overlay_latest_reviews(self, facts: list[FinancialFact]) -> list[FinancialFact]:
        """Apply latest immutable human review status as an overlay — NEVER overwriting raw_value."""
        if self.sqlite_path is None or not self.sqlite_path.exists() or not facts:
            return facts
        with self._connect() as db:
            exists = db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='fact_human_reviews'"
            ).fetchone()
            if not exists:
                return facts
            rows = db.execute(
                "SELECT fact_id, resulting_status, reviewer_id, corrected_raw_value, "
                "corrected_metric, reviewed_at FROM fact_human_reviews ORDER BY rowid ASC"
            ).fetchall()
        latest: dict[str, tuple] = {}
        for r in rows:
            latest[r[0]] = r
        out: list[FinancialFact] = []
        for f in facts:
            rev = latest.get(f.fact_id)
            if rev:
                _, status, reviewer_id, corr_val, corr_metric, rev_at = rev
                out.append(
                    f.model_copy(
                        update={
                            "review_status": status,
                            "human_verified": (status in {"human_confirmed", "human_corrected"}),
                            "human_corrected_value": corr_val,
                            "human_corrected_metric": corr_metric,
                            "last_reviewer_id": reviewer_id,
                            "last_reviewed_at": rev_at,
                        }
                    )
                )
            else:
                out.append(f)
        return out

    def get_fact(self, fact_id: str) -> FinancialFact | None:
        return next((f for f in self.all_facts() if f.fact_id == fact_id), None)

    def record_human_review(self, fact_id: str, req: FactReviewRequest) -> FactReviewRecord | None:
        """Append immutable human review record — original extracted value is NEVER overwritten."""
        import uuid

        fact = self.get_fact(fact_id)
        if fact is None:
            return None

        status_map: dict[str, ReviewStatus] = {
            "confirm": "human_confirmed",
            "reject": "human_rejected",
            "correct_value": "human_corrected",
            "correct_metric": "human_corrected",
            "flag_ambiguous_unit": "flagged_ambiguous_unit",
            "flag_incorrect_period": "flagged_incorrect_period",
        }
        resulting_status = status_map[req.action]
        now = _now()
        review_id = f"REV-{uuid.uuid4().hex[:10]}"
        record = FactReviewRecord(
            review_id=review_id,
            fact_id=fact_id,
            action=req.action,
            resulting_status=resulting_status,
            reviewer_id=req.reviewer_id.strip(),
            reason=req.reason.strip(),
            original_raw_value=fact.raw_value,
            original_metric=fact.normalized_metric,
            corrected_raw_value=req.corrected_raw_value,
            corrected_metric=req.corrected_metric,
            source_page_checked=req.source_page_checked,
            reviewed_at=now,
        )
        if self.sqlite_path is not None:
            with self._connect() as db:
                db.execute(
                    """
                    INSERT INTO fact_human_reviews
                    (review_id, fact_id, action, resulting_status, reviewer_id, reason,
                     original_raw_value, original_metric, corrected_raw_value, corrected_metric,
                     source_page_checked, reviewed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.review_id,
                        record.fact_id,
                        record.action,
                        record.resulting_status,
                        record.reviewer_id,
                        record.reason,
                        record.original_raw_value,
                        record.original_metric,
                        record.corrected_raw_value,
                        record.corrected_metric,
                        record.source_page_checked,
                        record.reviewed_at,
                    ),
                )
                db.execute(
                    """
                    INSERT INTO fact_audit_history
                    (fact_id, semantic_key, action, version, source_document_id, source_checksum, raw_value, note, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        fact.fact_id,
                        _semantic_key(fact),
                        f"human_review:{req.action}",
                        fact.version,
                        fact.document_id,
                        fact.source_checksum,
                        fact.raw_value,
                        f"reviewer={record.reviewer_id} | {record.reason}"
                        + (
                            f" | corrected_value={record.corrected_raw_value}"
                            if record.corrected_raw_value
                            else ""
                        )
                        + (
                            f" | corrected_metric={record.corrected_metric}"
                            if record.corrected_metric
                            else ""
                        ),
                        now,
                    ),
                )
        return record

    def list_reviews(self, fact_id: str | None = None) -> list[FactReviewRecord]:
        if self.sqlite_path is None or not self.sqlite_path.exists():
            return []
        with self._connect() as db:
            exists = db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='fact_human_reviews'"
            ).fetchone()
            if not exists:
                return []
            if fact_id:
                rows = db.execute(
                    "SELECT review_id, fact_id, action, resulting_status, reviewer_id, reason, "
                    "original_raw_value, original_metric, corrected_raw_value, corrected_metric, "
                    "source_page_checked, reviewed_at FROM fact_human_reviews "
                    "WHERE fact_id = ? ORDER BY rowid DESC",
                    (fact_id,),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT review_id, fact_id, action, resulting_status, reviewer_id, reason, "
                    "original_raw_value, original_metric, corrected_raw_value, corrected_metric, "
                    "source_page_checked, reviewed_at FROM fact_human_reviews ORDER BY rowid DESC LIMIT 200"
                ).fetchall()
        return [
            FactReviewRecord(
                review_id=r[0],
                fact_id=r[1],
                action=r[2],
                resulting_status=r[3],
                reviewer_id=r[4],
                reason=r[5],
                original_raw_value=r[6],
                original_metric=r[7],
                corrected_raw_value=r[8],
                corrected_metric=r[9],
                source_page_checked=r[10],
                reviewed_at=r[11],
            )
            for r in rows
        ]

    def query(
        self,
        *,
        ticker: str | None = None,
        statement_type: str | None = None,
        metric: str | None = None,
        financial_year: str | None = None,
        fiscal_quarter: str | None = None,
        basis: str | None = None,
        include_quarters: bool = True,
    ) -> list[FinancialFact]:
        facts = self.all_facts()
        out: list[FinancialFact] = []
        t_up = ticker.strip().upper() if ticker else None
        for f in facts:
            if t_up and f.ticker.upper() != t_up and f.company_id.upper() != t_up:
                continue
            if statement_type and f.statement_type != statement_type:
                continue
            if metric and f.normalized_metric != metric:
                continue
            if financial_year and f.financial_year != financial_year:
                continue
            if fiscal_quarter is not None:
                if f.fiscal_quarter != fiscal_quarter:
                    continue
            elif not include_quarters and f.fiscal_quarter is not None:
                continue
            if basis and basis != "all":
                if f.consolidated_or_standalone != basis and f.consolidated_or_standalone != "both":
                    continue
            out.append(f)
        out.sort(key=lambda x: (x.financial_year, x.fiscal_quarter or "ZZ", x.normalized_metric))
        return out

    def audit_history(self, semantic_key_prefix: str | None = None) -> list[dict]:
        if self.sqlite_path is None or not self.sqlite_path.exists():
            return []
        with self._connect() as db:
            if semantic_key_prefix:
                rows = db.execute(
                    "SELECT fact_id, semantic_key, action, version, source_document_id, raw_value, recorded_at "
                    "FROM fact_audit_history WHERE semantic_key LIKE ? ORDER BY id DESC LIMIT 100",
                    (f"{semantic_key_prefix}%",),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT fact_id, semantic_key, action, version, source_document_id, raw_value, recorded_at "
                    "FROM fact_audit_history ORDER BY id DESC LIMIT 100"
                ).fetchall()
        return [
            {
                "fact_id": r[0],
                "semantic_key": r[1],
                "action": r[2],
                "version": r[3],
                "source_document_id": r[4],
                "raw_value": r[5],
                "recorded_at": r[6],
            }
            for r in rows
        ]
