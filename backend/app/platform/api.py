"""Typed FastAPI router for Phase 5/5.1 Unified Research & Decision Intelligence Platform."""

import re
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse

from app.core.config import is_vercel_runtime
from app.financial.api import get_fact_store
from app.financial.store import FinancialFactStore
from app.forecast_integrity.api import get_forecast_store
from app.forecast_integrity.store import ForecastAuditStore
from app.platform.report_engine import (
    PLATFORM_VERSION,
    assemble_research_report,
    build_company_overview,
    build_dashboard_summary,
    get_runtime_capabilities,
    render_report_csv,
    render_report_html,
)
from app.platform.schemas import (
    DashboardSummaryResponse,
    UnifiedReportRequest,
    UnifiedResearchReport,
)
from app.platform.store import DEFAULT_PLATFORM_DB, ResearchReportStore
from app.research.api import research_index
from app.research.registry import load_companies
from app.risk_intelligence.api import get_risk_store
from app.risk_intelligence.store import RiskAuditStore

router = APIRouter(prefix="/api/platform", tags=["unified-platform"])


@lru_cache
def get_report_store() -> ResearchReportStore:
    return ResearchReportStore(None if is_vercel_runtime() else DEFAULT_PLATFORM_DB)


@router.get("/status")
def platform_status(rstore: ResearchReportStore = Depends(get_report_store)):
    caps = get_runtime_capabilities()
    return {
        "status": "ok",
        "phase": "phase-5.1-product-readiness",
        "version": PLATFORM_VERSION,
        "zero_cost_compliant": True,
        "llm_used": False,
        "runtime_environment": caps["runtime_environment"],
        "persistence_enabled": caps["persistence_enabled"],
        "review_auth_mode": caps["review_auth_mode"],
        "coding_model_vs_runtime": (
            "An AI coding assistant was used during software development only; "
            "at application runtime FinQuant-AI executes zero LLM/API calls."
        ),
        "modules": [
            "evidence_intelligence (Phase 1)",
            "financial_intelligence (Phase 2/2.1)",
            "claim_verification (Phase 2/2.1)",
            "forecast_integrity (Phase 3/3.1)",
            "risk_intelligence (Phase 4/4.1)",
            "unified_report_engine (Phase 5/5.1)",
        ],
        "persisted_reports_count": len(rstore.list_reports(limit=100)),
    }


@router.get("/runtime-capabilities")
def platform_runtime_capabilities():
    return get_runtime_capabilities()


@router.get("/dashboard/summary", response_model=DashboardSummaryResponse)
def platform_dashboard_summary(
    ridx=Depends(research_index),
    fstore: FinancialFactStore = Depends(get_fact_store),
    fcstore: ForecastAuditStore = Depends(get_forecast_store),
    rkstore: RiskAuditStore = Depends(get_risk_store),
):
    return build_dashboard_summary(
        research_idx=ridx,
        fact_store=fstore,
        forecast_store=fcstore,
        risk_store=rkstore,
    )


@router.get("/companies")
def platform_companies(
    ridx=Depends(research_index),
    fstore: FinancialFactStore = Depends(get_fact_store),
    fcstore: ForecastAuditStore = Depends(get_forecast_store),
    rkstore: RiskAuditStore = Depends(get_risk_store),
):
    items = []
    for co in load_companies():
        ov = build_company_overview(
            co.nse_symbol,
            research_idx=ridx,
            fact_store=fstore,
            forecast_store=fcstore,
            risk_store=rkstore,
        )
        if ov:
            items.append(ov.model_dump(mode="json"))
    return {"count": len(items), "companies": items}


@router.get("/companies/{ticker}/overview")
def platform_company_overview(
    ticker: str,
    ridx=Depends(research_index),
    fstore: FinancialFactStore = Depends(get_fact_store),
    fcstore: ForecastAuditStore = Depends(get_forecast_store),
    rkstore: RiskAuditStore = Depends(get_risk_store),
):
    ov = build_company_overview(
        ticker,
        research_idx=ridx,
        fact_store=fstore,
        forecast_store=fcstore,
        risk_store=rkstore,
    )
    if ov is None:
        raise HTTPException(status_code=404, detail=f"Unknown issuer ticker: {ticker.upper()}")
    return ov.model_dump(mode="json")


@router.post("/reports/generate", response_model=UnifiedResearchReport)
def generate_report(
    req: UnifiedReportRequest,
    ridx=Depends(research_index),
    fstore: FinancialFactStore = Depends(get_fact_store),
    fcstore: ForecastAuditStore = Depends(get_forecast_store),
    rkstore: RiskAuditStore = Depends(get_risk_store),
    rstore: ResearchReportStore = Depends(get_report_store),
):
    report = assemble_research_report(
        req,
        research_idx=ridx,
        fact_store=fstore,
        forecast_store=fcstore,
        risk_store=rkstore,
    )
    if report is None:
        raise HTTPException(status_code=404, detail=f"Unknown issuer ticker: {req.ticker}")
    rstore.save(report)
    return report


@router.get("/reports")
def list_reports(
    ticker: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    rstore: ResearchReportStore = Depends(get_report_store),
):
    rows = rstore.list_reports(ticker=ticker, limit=limit)
    return {"total": len(rows), "reports": rows}


@router.get("/reports/{research_id}", response_model=UnifiedResearchReport)
def get_report(
    research_id: str,
    rstore: ResearchReportStore = Depends(get_report_store),
):
    report = rstore.get(research_id)
    if report is None:
        raise HTTPException(status_code=404, detail=f"Report ID not found: {research_id}")
    return report


@router.get("/reports/{research_id}/reproducibility")
def get_report_reproducibility(
    research_id: str,
    fcstore: ForecastAuditStore = Depends(get_forecast_store),
    rkstore: RiskAuditStore = Depends(get_risk_store),
    rstore: ResearchReportStore = Depends(get_report_store),
):
    res = rstore.verify_reproducibility(research_id, forecast_store=fcstore, risk_store=rkstore)
    if res is None:
        raise HTTPException(status_code=404, detail=f"Report ID not found: {research_id}")
    return res


def _safe_filename(stem: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", stem)[:80]


@router.get("/reports/{research_id}/markdown", response_class=PlainTextResponse)
def get_report_markdown(
    research_id: str,
    rstore: ResearchReportStore = Depends(get_report_store),
):
    report = rstore.get(research_id)
    if report is None:
        raise HTTPException(status_code=404, detail=f"Report ID not found: {research_id}")
    return PlainTextResponse(
        content=report.markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{_safe_filename(research_id)}.md"'},
    )


@router.get("/reports/{research_id}/csv")
def get_report_csv(
    research_id: str,
    rstore: ResearchReportStore = Depends(get_report_store),
):
    report = rstore.get(research_id)
    if report is None:
        raise HTTPException(status_code=404, detail=f"Report ID not found: {research_id}")
    return PlainTextResponse(
        content=render_report_csv(report),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{_safe_filename(research_id)}.csv"'
        },
    )


@router.get("/reports/{research_id}/html", response_class=HTMLResponse)
def get_report_html(
    research_id: str,
    rstore: ResearchReportStore = Depends(get_report_store),
):
    report = rstore.get(research_id)
    if report is None:
        raise HTTPException(status_code=404, detail=f"Report ID not found: {research_id}")
    return HTMLResponse(content=render_report_html(report))
