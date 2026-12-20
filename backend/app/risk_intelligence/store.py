"""Append-only SQLite audit store for Phase 4 risk & portfolio analyses."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_RISK_DB = Path(__file__).resolve().parents[3] / "data" / "risk_audit.sqlite3"


class RiskAuditStore:
    """Immutable historical risk report snapshots (never overwrites prior runs)."""

    def __init__(self, path: Path | None = DEFAULT_RISK_DB):
        self.path = path
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as db:
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS risk_analyses (
                        analysis_id TEXT PRIMARY KEY,
                        kind TEXT NOT NULL,
                        symbols TEXT NOT NULL,
                        data_sha256 TEXT,
                        created_at TEXT NOT NULL,
                        payload TEXT NOT NULL
                    )
                    """
                )

    def _connect(self) -> sqlite3.Connection:
        assert self.path is not None
        return sqlite3.connect(self.path, timeout=10)

    def save(
        self,
        analysis_id: str,
        kind: str,
        symbols: list[str],
        data_sha256: str | None,
        payload: dict,
    ) -> None:
        if self.path is None:
            return
        with self._connect() as db:
            db.execute(
                "INSERT INTO risk_analyses (analysis_id, kind, symbols, data_sha256, created_at, payload) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    analysis_id,
                    kind,
                    ",".join(symbols),
                    data_sha256,
                    datetime.now(timezone.utc).isoformat(),
                    json.dumps(payload),
                ),
            )

    def get(self, analysis_id: str) -> dict | None:
        if self.path is None or not self.path.exists():
            return None
        with self._connect() as db:
            row = db.execute(
                "SELECT analysis_id, kind, symbols, data_sha256, created_at, payload "
                "FROM risk_analyses WHERE analysis_id = ?",
                (analysis_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "analysis_id": row[0],
            "kind": row[1],
            "symbols": row[2].split(","),
            "data_sha256": row[3],
            "created_at": row[4],
            "result": json.loads(row[5]),
        }

    def list_by_symbol(
        self,
        symbol: str | None = None,
        kind: str | None = None,
        limit: int = 20,
    ) -> list[dict]:
        if self.path is None or not self.path.exists():
            return []
        clauses: list[str] = []
        params: list[object] = []
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        if symbol:
            sym_up = symbol.strip().upper()
            clauses.append("(',' || UPPER(symbols) || ',') LIKE ?")
            params.append(f"%,{sym_up},%")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as db:
            rows = db.execute(
                f"SELECT analysis_id, kind, symbols, data_sha256, created_at, payload "
                f"FROM risk_analyses {where} ORDER BY created_at DESC LIMIT ?",
                (*params, limit),
            ).fetchall()
        return [
            {
                "analysis_id": r[0],
                "kind": r[1],
                "symbols": r[2].split(","),
                "data_sha256": r[3],
                "created_at": r[4],
                "result": json.loads(r[5]),
            }
            for r in rows
        ]
