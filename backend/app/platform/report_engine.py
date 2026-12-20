"""Deterministic 8-section Unified Research Report assembler uniting Phases 1–4.1 (ZERO LLM)."""

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.financial.claims import verify_claim
from app.financial.formulas import (
    compute_free_cash_flow,
    compute_growth_rate,
    compute_ratio,
    synthesize_total_borrowings,
)
from app.financial.normalizer import accounting_standard_origin
from app.financial.schemas import ClaimVerifyRequest
from app.financial.store import DEFAULT_SNAPSHOT_PATH, FinancialFactStore
from app.financial.taxonomy import is_banking_company
from app.forecast_integrity.calendar import CALENDAR_VERSION
from app.forecast_integrity.store import ForecastAuditStore
from app.platform.schemas import (
    CapabilityState,
    CapabilityStatus,
    CompanyOverviewResponse,
    ReportSection,
    ResearchContext,
    UnifiedReportRequest,
    UnifiedResearchReport,
)
from app.research.index import IndiaResearchIndex
from app.research.registry import get_company
from app.research.schemas import ResearchSearchRequest
from app.risk_intelligence.store import RiskAuditStore

PLATFORM_VERSION = "phase5-1.0.0"
REPORTS_DIR = Path(__file__).resolve().parents[2] / "evaluations" / "reports"
PHASE3_1_REPORT = REPORTS_DIR / "phase3_1_eval_report.json"
PHASE4_REPORT = REPORTS_DIR / "phase4_eval_report.json"
PHASE4_1_REPORT = REPORTS_DIR / "phase4_1_eval_report.json"


def _file_sha12(path: Path) -> str:
    if not path.exists():
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _load_json_safe(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _forecast_snapshot(
    ticker: str, forecast_store: ForecastAuditStore | None
) -> tuple[dict[str, Any] | None, list[str]]:
    if forecast_store is not None:
        latest = forecast_store.latest(ticker)
        if latest is not None:
            return latest.model_dump(mode="json"), [latest.run_id]
    rep = _load_json_safe(PHASE3_1_REPORT)
    if rep:
        matches = [r for r in rep.get("results", []) if r.get("ticker") == ticker]
        if matches:
            return {
                "source": "phase3_1_eval_report.json",
                "generated_at": rep.get("generated_at"),
                "calendar_version": rep.get("calendar_version", CALENDAR_VERSION),
                "runs": matches,
            }, [f"snapshot:{_file_sha12(PHASE3_1_REPORT)}"]
    return None, []


def _risk_snapshot(ticker: str) -> tuple[dict[str, Any] | None, list[str]]:
    rep4 = _load_json_safe(PHASE4_REPORT)
    if rep4 and ticker in rep4.get("asset_risk", {}):
        out: dict[str, Any] = {
            "source": "phase4_eval_report.json",
            "generated_at": rep4.get("generated_at"),
            "asset_risk": rep4["asset_risk"][ticker],
        }
        rep41 = _load_json_safe(PHASE4_1_REPORT)
        if rep41 and ticker in {"RELIANCE", "HDFCBANK", "INFY", "TCS"}:
            out["portfolio_backtest_reference"] = {
                "note": "From 4-stock equal-weight + 10% cash reference portfolio (Phase 4.1).",
                "rebalancing_0pct_cash_10bps": rep41.get("rebalancing_0pct_cash_10bps", []),
                "var_es_backtests": rep41.get("var_es_backtests", {}),
            }
        return out, [f"snapshot:{_file_sha12(PHASE4_REPORT)}"]
    return None, []


def build_company_overview(
    ticker: str,
    *,
    research_idx: IndiaResearchIndex,
    fact_store: FinancialFactStore,
    forecast_store: ForecastAuditStore | None = None,
    risk_store: RiskAuditStore | None = None,
) -> CompanyOverviewResponse | None:
    t_up = ticker.strip().upper()
    co = get_company(t_up)
    if co is None:
        return None

    now_iso = datetime.now(timezone.utc).isoformat()
    docs = [d for d in research_idx.documents if d.ticker.upper() == t_up]
    extracted_docs = [
        d for d in docs if d.extraction_status in {"extracted", "partial_ocr_required"}
    ]
    blocked_docs = [d for d in docs if d.extraction_status == "inaccessible"]
    facts = fact_store.query(ticker=t_up, include_quarters=True)
    fys = sorted({f.financial_year for f in facts})
    latest_period = (
        fys[-1] if fys else (max((d.financial_year for d in extracted_docs), default=None))
    )
    last_ing = max((d.downloaded_at for d in extracted_docs if d.downloaded_at), default=None)
    fc_data, fc_ids = _forecast_snapshot(t_up, forecast_store)
    rk_data, rk_ids = _risk_snapshot(t_up)

    # Explicit capability states
    if len(extracted_docs) == 0:
        ev_state: CapabilityState = "INACCESSIBLE" if blocked_docs else "MISSING_DATA"
    elif len(extracted_docs) < len(docs):
        ev_state = "PARTIALLY_AVAILABLE"
    else:
        ev_state = "AVAILABLE"

    if len(facts) == 0:
        fin_state: CapabilityState = "MISSING_DATA"
    elif len(facts) >= 20 and len(fys) >= 2:
        fin_state = "AVAILABLE"
    else:
        fin_state = "PARTIALLY_AVAILABLE"

    clm_state: CapabilityState = "AVAILABLE" if len(facts) >= 4 else "MISSING_DATA"
    fc_state: CapabilityState = "AVAILABLE" if fc_data else "MISSING_DATA"
    rk_state: CapabilityState = "AVAILABLE" if rk_data else "MISSING_DATA"

    capabilities = [
        CapabilityStatus(
            module="Evidence Intelligence (Phase 1)",
            state=ev_state,
            summary=f"{len(extracted_docs)}/{len(docs)} manifest filings extracted.",
            coverage_detail={
                "extracted": len(extracted_docs),
                "registered": len(docs),
                "inaccessible": len(blocked_docs),
            },
        ),
        CapabilityStatus(
            module="Financial Intelligence (Phase 2/2.1)",
            state=fin_state,
            summary=f"{len(facts)} traceable facts ({sum(1 for f in facts if f.human_verified)} human-verified).",
            coverage_detail={
                "facts_count": len(facts),
                "human_verified": sum(1 for f in facts if f.human_verified),
                "financial_years": fys,
                "standards": sorted({f.accounting_standard for f in facts}),
            },
        ),
        CapabilityStatus(
            module="Claim Verification (Phase 2/2.1)",
            state=clm_state,
            summary="Deterministic template verifier ready (zero LLM)."
            if clm_state == "AVAILABLE"
            else "Insufficient extracted facts for verification.",
        ),
        CapabilityStatus(
            module="Forecast Integrity (Phase 3/3.1)",
            state=fc_state,
            summary=f"Walk-forward validation available ({len(fc_ids)} ref)."
            if fc_data
            else "No persisted forecast validation run yet.",
        ),
        CapabilityStatus(
            module="Risk Intelligence (Phase 4/4.1)",
            state=rk_state,
            summary=f"5-year statistical risk & VaR/ES snapshot available ({len(rk_ids)} ref)."
            if rk_data
            else "No persisted risk analysis snapshot yet.",
        ),
    ]

    notices: list[str] = []
    if not extracted_docs:
        notices.append(f"No filings indexed for {t_up}; manual local PDF ingestion required.")
    elif len(extracted_docs) < len(docs):
        notices.append(
            f"{len(docs) - len(extracted_docs)} registered document(s) remain pending/inaccessible."
        )
    if t_up == "TATAMOTORS_LEGACY":
        notices.append(
            "Historical pre-demerger entity valid through 2025-10-13; never merge with TMPV or TMCV."
        )
    if t_up in {"TMPV", "TMCV"}:
        notices.append("Post-demerger successor entity (predecessor: TATAMOTORS_LEGACY).")
    if any(f.accounting_standard.startswith("SEC_20F") for f in facts):
        notices.append(
            "Financial facts sourced from SEC Form 20-F (not domestic IndAS/RBI statutory filings)."
        )
    if risk_store is None:
        pass

    ctx = ResearchContext(
        research_id=f"CTX-{t_up}-{uuid.uuid4().hex[:8]}",
        company_id=co.company_id,
        legal_issuer=co.legal_issuer,
        ticker=t_up,
        exchange=co.exchange,
        isin=co.isin,
        research_as_of_date=datetime.now(timezone.utc).date().isoformat(),
        data_retrieved_at=now_iso,
        reporting_period=latest_period or "UNAVAILABLE",
        selected_document_ids=[d.document_id for d in extracted_docs],
        source_manifest_version=f"manifest-{_file_sha12(research_idx.manifest_path)}",
        financial_fact_snapshot_version=f"facts-{_file_sha12(DEFAULT_SNAPSHOT_PATH)}",
        forecast_run_ids=fc_ids,
        risk_analysis_ids=rk_ids,
        configuration_version=PLATFORM_VERSION,
    )

    return CompanyOverviewResponse(
        context=ctx,
        sector=co.sector,
        industry=co.industry,
        bse_code=co.bse_code,
        is_active=co.is_active,
        predecessor_company_id=co.predecessor_company_id,
        valid_from=co.valid_from,
        valid_until=co.valid_until,
        corporate_events=[e.model_dump(mode="json") for e in co.corporate_events],
        identity_note=co.identity_note,
        available_filings_count=len(extracted_docs),
        total_manifest_filings=len(docs),
        latest_reporting_period=latest_period,
        last_successful_ingestion=last_ing,
        capabilities=capabilities,
        missing_data_notices=notices,
    )


def render_report_markdown(report: UnifiedResearchReport) -> str:
    """Deterministic Markdown dossier renderer (zero LLM)."""
    c = report.context
    lines = [
        f"# FinQuant-AI Research Dossier — {c.legal_issuer} ({c.ticker})",
        "",
        f"- **Research ID:** `{report.research_id}`",
        f"- **Company ID:** `{c.company_id}` | **ISIN:** `{c.isin or 'N/A'}` | **Exchange:** `{c.exchange}`",
        f"- **As-of Date:** `{c.research_as_of_date}` | **Reporting Period:** `{c.reporting_period}`",
        f"- **Overall Completeness:** `{report.overall_completeness}` | **LLM Used:** `false` (₹0 recurring cost)",
        f"- **Report SHA-256:** `{report.report_sha256[:16]}`",
        "",
        f"> {report.disclaimer}",
        "",
        "## Executive Summary",
        report.executive_summary,
        "",
    ]
    for sec in report.sections:
        lines.append(f"## Section {sec.number} — {sec.title} (`{sec.status}`)")
        if sec.warnings:
            for w in sec.warnings:
                lines.append(f"- **Warning:** {w}")
        lines.append("```json")
        lines.append(json.dumps(sec.data, indent=2, default=str)[:4000])
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def assemble_research_report(
    req: UnifiedReportRequest,
    *,
    research_idx: IndiaResearchIndex,
    fact_store: FinancialFactStore,
    forecast_store: ForecastAuditStore | None = None,
    risk_store: RiskAuditStore | None = None,
) -> UnifiedResearchReport | None:
    """Deterministically assemble all 8 research report sections across Phases 1–4.1."""
    overview = build_company_overview(
        req.ticker,
        research_idx=research_idx,
        fact_store=fact_store,
        forecast_store=forecast_store,
        risk_store=risk_store,
    )
    if overview is None:
        return None

    t_up = req.ticker.upper()
    co = get_company(t_up)
    assert co is not None
    is_bank = is_banking_company(t_up, co.sector)
    now_iso = datetime.now(timezone.utc).isoformat()
    docs = [d for d in research_idx.documents if d.ticker.upper() == t_up]
    extracted_docs = [
        d for d in docs if d.extraction_status in {"extracted", "partial_ocr_required"}
    ]
    missing_docs = [
        d for d in docs if d.extraction_status not in {"extracted", "partial_ocr_required"}
    ]
    facts = fact_store.query(ticker=t_up, include_quarters=True)

    # Section 1 — Company Profile
    s1 = ReportSection(
        number=1,
        key="company_profile",
        title="Company Profile & Corporate-Action Lineage",
        status="AVAILABLE",
        data={
            "company_id": co.company_id,
            "legal_issuer": co.legal_issuer,
            "nse_symbol": co.nse_symbol,
            "bse_code": co.bse_code,
            "isin": co.isin,
            "sector": co.sector,
            "industry": co.industry,
            "is_banking_issuer": is_bank,
            "is_active": co.is_active,
            "predecessor_company_id": co.predecessor_company_id,
            "valid_from": co.valid_from,
            "valid_until": co.valid_until,
            "corporate_events": [e.model_dump(mode="json") for e in co.corporate_events],
            "research_as_of_date": overview.context.research_as_of_date,
        },
        warnings=[overview.identity_note] if overview.identity_note else [],
    )

    # Section 2 — Data Coverage
    stds = sorted({f.accounting_standard for f in facts})
    s2 = ReportSection(
        number=2,
        key="data_coverage",
        title="Data Coverage & Source Freshness",
        status=overview.capabilities[0].state,
        data={
            "documents_extracted": [d.document_id for d in extracted_docs],
            "documents_missing_or_blocked": [
                {
                    "document_id": d.document_id,
                    "status": d.extraction_status,
                    "reason": d.failure_reason,
                }
                for d in missing_docs
            ],
            "facts_extracted": len(facts),
            "human_verified_facts": sum(1 for f in facts if f.human_verified),
            "accounting_standards": stds,
            "accounting_origins": sorted({accounting_standard_origin(s) for s in stds}),
            "last_successful_ingestion": overview.last_successful_ingestion,
        },
        warnings=overview.missing_data_notices,
    )

    # Section 3 — Financial Evidence & Claim Verification
    ev_items = []
    if extracted_docs:
        q = (
            req.evidence_query
            or f"{t_up} revenue risk factors strategic priorities financial performance"
        )
        sres = research_idx.search(
            ResearchSearchRequest(query=q, ticker=t_up, strategy="bm25", top_k=3)
        )
        ev_items = [
            {
                "chunk_id": it.chunk_id,
                "document_id": it.document_id,
                "page": it.page_start,
                "section": it.section,
                "source_url": it.source_url,
                "excerpt": it.excerpt[:320],
            }
            for it in sres.results
        ]
    claim_results = [
        verify_claim(
            ClaimVerifyRequest(
                claim=clm,
                ticker=t_up,
                financial_year=req.financial_year,
                comparison_year=req.comparison_year,
                basis=req.basis,
            ),
            fact_store,
        ).model_dump(mode="json")
        for clm in req.claims_to_verify
    ]
    s3 = ReportSection(
        number=3,
        key="financial_evidence",
        title="Financial Evidence & Claim Verification",
        status="AVAILABLE" if ev_items else "MISSING_DATA",
        data={
            "key_citations": ev_items,
            "claim_verifications": claim_results,
            "note": "Citation ID traceability guarantees source linkage, NOT independent semantic entailment.",
        },
    )

    # Section 4 — Fundamental Analysis (deterministic Decimal metrics!)
    def _ff(metric: str, fy: str):
        hits = fact_store.query(
            ticker=t_up, metric=metric, financial_year=fy, basis=req.basis, include_quarters=False
        )
        if hits:
            return hits[0]
        if metric == "total_borrowings":
            lt = _ff("long_term_borrowings", fy)
            st = _ff("short_term_borrowings", fy)
            return synthesize_total_borrowings(lt, st)
        return None

    metrics_out = []
    metric_pairs = [
        ("growth", "revenue_growth", "revenue_from_operations", None),
        ("growth", "pat_growth", "profit_after_tax", None),
        ("ratio_pct", "net_profit_margin", "profit_after_tax", "revenue_from_operations"),
    ]
    if is_bank:
        metric_pairs.extend(
            [
                ("growth", "nii_growth", "net_interest_income", None),
                ("growth", "deposits_growth", "deposits", None),
                ("ratio_pct", "credit_to_deposit_ratio", "advances", "deposits"),
            ]
        )
    else:
        metric_pairs.extend(
            [
                ("ratio_pct", "operating_margin", "ebit", "revenue_from_operations"),
                ("ratio", "debt_to_equity", "total_borrowings", "total_equity"),
                ("ratio", "current_ratio", "current_assets", "current_liabilities"),
                ("fcf", "free_cash_flow", "operating_cash_flow", "capital_expenditure"),
            ]
        )
    for kind, fid, m1, m2 in metric_pairs:
        if kind == "growth":
            a, b = _ff(m1, req.financial_year), _ff(m1, req.comparison_year)
            if a and b:
                metrics_out.append(compute_growth_rate(fid, a, b).model_dump(mode="json"))
        elif kind in {"ratio", "ratio_pct"} and m2:
            a, b = _ff(m1, req.financial_year), _ff(m2, req.financial_year)
            if a and b:
                metrics_out.append(
                    compute_ratio(fid, a, b, as_percent=(kind == "ratio_pct")).model_dump(
                        mode="json"
                    )
                )
        elif kind == "fcf" and m2:
            a, b = _ff(m1, req.financial_year), _ff(m2, req.financial_year)
            if a and b:
                metrics_out.append(compute_free_cash_flow(a, b).model_dump(mode="json"))

    s4 = ReportSection(
        number=4,
        key="fundamental_analysis",
        title="Deterministic Fundamental Analysis",
        status="AVAILABLE" if metrics_out else ("PARTIALLY_AVAILABLE" if facts else "MISSING_DATA"),
        data={
            "financial_year": req.financial_year,
            "comparison_year": req.comparison_year,
            "basis": req.basis,
            "is_banking_issuer": is_bank,
            "computed_metrics": metrics_out,
            "industrial_ratios_not_applicable": (
                ["debt_to_equity", "current_ratio", "free_cash_flow"] if is_bank else []
            ),
        },
        warnings=["Banking issuer: industrial leverage/liquidity ratios omitted as NOT_APPLICABLE."]
        if is_bank
        else [],
    )

    # Section 5 — Forecast Integrity
    fc_data, fc_ids = _forecast_snapshot(t_up, forecast_store)
    s5 = ReportSection(
        number=5,
        key="forecast_integrity",
        title="Forecast Integrity & Out-of-Sample Validation",
        status="AVAILABLE" if fc_data else "MISSING_DATA",
        data=fc_data or {"note": "No persisted forecast validation run for this issuer."},
        warnings=[
            "NO_DEMONSTRATED_EDGE is a valid statistical finding, NOT a negative investment rating."
        ],
    )

    # Section 6 — Risk Analysis
    rk_data, rk_ids = _risk_snapshot(t_up)
    s6 = ReportSection(
        number=6,
        key="risk_analysis",
        title="Statistical Risk, Drawdowns & Backtesting",
        status="AVAILABLE" if rk_data else "MISSING_DATA",
        data=rk_data or {"note": "No persisted statistical risk snapshot for this issuer."},
        warnings=[
            "Historical volatility, drawdown, VaR, and CVaR do NOT guarantee future maximum loss bounds."
        ],
    )

    # Section 7 — Missing Evidence & Limitations
    missing_items = list(overview.missing_data_notices)
    if sum(1 for f in facts if f.human_verified) < len(facts):
        missing_items.append(
            f"{len(facts) - sum(1 for f in facts if f.human_verified)}/{len(facts)} financial facts are not yet human-verified."
        )
    s7 = ReportSection(
        number=7,
        key="limitations_and_gaps",
        title="Missing Evidence, Data Gaps & Analytical Limitations",
        status="AVAILABLE",
        data={
            "missing_data_notices": missing_items,
            "no_llm_used": True,
            "zero_recurring_cost": True,
            "governance_note": (
                "FinQuant-AI separates evidence, accounting facts, statistical forecast validation, "
                "and market risk rather than collapsing them into an unexplained black-box score."
            ),
        },
    )

    # Section 8 — Provenance & Reproducibility
    ctx = overview.context.model_copy(
        update={
            "research_id": f"RPT-{t_up}-{uuid.uuid4().hex[:8]}",
            "forecast_run_ids": fc_ids,
            "risk_analysis_ids": rk_ids,
        }
    )
    s8 = ReportSection(
        number=8,
        key="provenance_audit",
        title="Provenance & Reproducibility Audit Trail",
        status="AVAILABLE",
        data=ctx.model_dump(mode="json"),
    )

    sections = [s1, s2, s3, s4, s5, s6, s7, s8]
    states = {s.status for s in sections[:6]}
    if "MISSING_DATA" in states or "INACCESSIBLE" in states:
        overall: CapabilityState = (
            "PARTIALLY_AVAILABLE" if "AVAILABLE" in states else "MISSING_DATA"
        )
    elif "PARTIALLY_AVAILABLE" in states:
        overall = "PARTIALLY_AVAILABLE"
    else:
        overall = "AVAILABLE"

    exec_summary = (
        f"{co.legal_issuer} ({t_up}) — {len(extracted_docs)}/{len(docs)} filings indexed, "
        f"{len(facts)} structured financial facts ({len(metrics_out)} deterministic metrics computed for "
        f"{req.financial_year}/{req.basis}). Forecast validation: {s5.status}. Risk snapshot: {s6.status}. "
        f"Overall completeness: {overall}. No LLM invoked (₹0 recurring cost)."
    )

    # Deterministic SHA-256 over core report content
    digest_payload = json.dumps(
        {
            "context": ctx.model_dump(mode="json"),
            "overall": overall,
            "sections": [s.model_dump(mode="json") for s in sections],
        },
        sort_keys=True,
        default=str,
    )
    sha = hashlib.sha256(digest_payload.encode()).hexdigest()

    report = UnifiedResearchReport(
        research_id=ctx.research_id,
        report_sha256=sha,
        context=ctx,
        executive_summary=exec_summary,
        overall_completeness=overall,
        sections=sections,
        markdown="",
        llm_used=False,
        generated_at=now_iso,
    )
    report.markdown = render_report_markdown(report)
    return report
