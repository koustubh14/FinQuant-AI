"""Append-only SQLite store for persisted Phase 5 unified research reports."""

import sqlite3
from pathlib import Path

from app.platform.schemas import UnifiedResearchReport

DEFAULT_PLATFORM_DB = Path(__file__).resolve().parents[3] / "data" / "research_reports.sqlite3"


class ResearchReportStore:
    """Immutable audit store preserving generated company research dossiers."""

    def __init__(self, path: Path | None = DEFAULT_PLATFORM_DB):
        self.path = path
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as db:
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS research_reports (
                        research_id TEXT PRIMARY KEY,
                        ticker TEXT NOT NULL,
                        company_id TEXT NOT NULL,
                        reporting_period TEXT NOT NULL,
                        report_sha256 TEXT NOT NULL,
                        overall_completeness TEXT NOT NULL,
                        generated_at TEXT NOT NULL,
                        payload TEXT NOT NULL
                    )
                    """
                )
                db.execute(
                    "CREATE INDEX IF NOT EXISTS idx_reports_ticker ON research_reports(ticker, generated_at DESC)"
                )

    def _connect(self) -> sqlite3.Connection:
        assert self.path is not None
        return sqlite3.connect(self.path, timeout=10)

    def save(self, report: UnifiedResearchReport) -> None:
        if self.path is None:
            return
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO research_reports
                (research_id, ticker, company_id, reporting_period, report_sha256,
                 overall_completeness, generated_at, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report.research_id,
                    report.context.ticker,
                    report.context.company_id,
                    report.context.reporting_period,
                    report.report_sha256,
                    report.overall_completeness,
                    report.generated_at,
                    report.model_dump_json(),
                ),
            )

    def get(self, research_id: str) -> UnifiedResearchReport | None:
        if self.path is None or not self.path.exists():
            return None
        with self._connect() as db:
            row = db.execute(
                "SELECT payload FROM research_reports WHERE research_id = ?",
                (research_id,),
            ).fetchone()
        return UnifiedResearchReport.model_validate_json(row[0]) if row else None

    def list_reports(self, ticker: str | None = None, limit: int = 30) -> list[dict]:
        if self.path is None or not self.path.exists():
            return []
        with self._connect() as db:
            if ticker:
                rows = db.execute(
                    "SELECT research_id, ticker, company_id, reporting_period, report_sha256, "
                    "overall_completeness, generated_at FROM research_reports "
                    "WHERE ticker = ? ORDER BY generated_at DESC LIMIT ?",
                    (ticker.upper(), limit),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT research_id, ticker, company_id, reporting_period, report_sha256, "
                    "overall_completeness, generated_at FROM research_reports "
                    "ORDER BY generated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            {
                "research_id": r[0],
                "ticker": r[1],
                "company_id": r[2],
                "reporting_period": r[3],
                "report_sha256": r[4],
                "overall_completeness": r[5],
                "generated_at": r[6],
            }
            for r in rows
        ]

    def verify_reproducibility(
        self,
        research_id: str,
        *,
        forecast_store=None,
        risk_store=None,
    ) -> dict | None:
        report = self.get(research_id)
        if report is None:
            return None
        checks: dict[str, str] = {}
        for rid in report.context.forecast_run_ids:
            if rid.startswith("snapshot:"):
                checks[rid] = "snapshot_file"
            elif forecast_store is not None and forecast_store.get(rid) is not None:
                checks[rid] = "retrievable"
            else:
                checks[rid] = "unavailable"
        for aid in report.context.risk_analysis_ids:
            if aid.startswith("snapshot:"):
                checks[aid] = "snapshot_file"
            elif risk_store is not None and risk_store.get(aid) is not None:
                checks[aid] = "retrievable"
            else:
                checks[aid] = "unavailable"
        all_ok = all(v != "unavailable" for v in checks.values())
        return {
            "research_id": research_id,
            "content_sha256": report.content_sha256,
            "report_sha256": report.report_sha256,
            "report_template_version": report.context.report_template_version,
            "formula_versions_count": len(report.context.formula_versions),
            "upstream_checks": checks,
            "reproducible": all_ok,
            "status": "SNAPSHOT_VERIFIED" if all_ok and checks else report.reproducibility_status,
        }
