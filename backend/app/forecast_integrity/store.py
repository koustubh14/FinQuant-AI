"""Immutable SQLite audit store for Phase 3 forecast validation runs."""

import sqlite3
from pathlib import Path

from app.forecast_integrity.schemas import ForecastValidationResponse

DEFAULT_FORECAST_DB = Path(__file__).resolve().parents[3] / "data" / "forecast_audit.sqlite3"


class ForecastAuditStore:
    """Append-only SQLite store preserving historical forecast runs & provenance."""

    def __init__(self, path: Path | None = DEFAULT_FORECAST_DB):
        self.path = path
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as db:
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS forecast_runs (
                        run_id TEXT PRIMARY KEY,
                        ticker TEXT NOT NULL,
                        target TEXT NOT NULL,
                        horizon INTEGER NOT NULL,
                        validation_mode TEXT NOT NULL,
                        overall_trust_status TEXT NOT NULL,
                        data_sha256 TEXT,
                        code_version TEXT NOT NULL,
                        generated_at TEXT NOT NULL,
                        payload TEXT NOT NULL
                    )
                    """
                )
                db.execute(
                    "CREATE INDEX IF NOT EXISTS idx_fcast_ticker ON forecast_runs(ticker, generated_at DESC)"
                )

    def _connect(self) -> sqlite3.Connection:
        assert self.path is not None
        return sqlite3.connect(self.path, timeout=10)

    def save_run(self, res: ForecastValidationResponse) -> None:
        if self.path is None:
            return
        sha = res.data_quality.provenance.data_sha256 if res.data_quality.provenance else None
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO forecast_runs
                (run_id, ticker, target, horizon, validation_mode, overall_trust_status,
                 data_sha256, code_version, generated_at, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    res.run_id,
                    res.ticker,
                    res.target,
                    res.horizon,
                    res.validation_mode,
                    res.overall_trust_status,
                    sha,
                    res.code_version,
                    res.generated_at,
                    res.model_dump_json(),
                ),
            )

    def history(self, ticker: str, limit: int = 20) -> list[dict]:
        if self.path is None or not self.path.exists():
            return []
        with self._connect() as db:
            rows = db.execute(
                "SELECT run_id, ticker, target, horizon, validation_mode, overall_trust_status, "
                "data_sha256, code_version, generated_at FROM forecast_runs "
                "WHERE ticker = ? ORDER BY generated_at DESC LIMIT ?",
                (ticker.upper(), limit),
            ).fetchall()
        return [
            {
                "run_id": r[0],
                "ticker": r[1],
                "target": r[2],
                "horizon": r[3],
                "validation_mode": r[4],
                "overall_trust_status": r[5],
                "data_sha256": r[6],
                "code_version": r[7],
                "generated_at": r[8],
            }
            for r in rows
        ]

    def get(self, run_id: str) -> ForecastValidationResponse | None:
        if self.path is None or not self.path.exists():
            return None
        with self._connect() as db:
            row = db.execute(
                "SELECT payload FROM forecast_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        return ForecastValidationResponse.model_validate_json(row[0]) if row else None

    def latest(self, ticker: str) -> ForecastValidationResponse | None:
        if self.path is None or not self.path.exists():
            return None
        with self._connect() as db:
            row = db.execute(
                "SELECT payload FROM forecast_runs WHERE ticker = ? ORDER BY generated_at DESC LIMIT 1",
                (ticker.upper(),),
            ).fetchone()
        return ForecastValidationResponse.model_validate_json(row[0]) if row else None
