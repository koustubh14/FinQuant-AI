"""Deterministic 8-section Unified Research Report assembler, exports, dashboard summary & runtime audit (ZERO LLM)."""

import csv
import hashlib
import html
import importlib.util
import io
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import ROOT, is_vercel_runtime, settings
from app.financial.api import review_auth_mode
from app.financial.claims import verify_claim
from app.financial.formulas import (
    FORMULA_REGISTRY,
    FORMULA_VERSION,
    compute_free_cash_flow,
    compute_growth_rate,
    compute_ratio,
    synthesize_total_borrowings,
)
from app.financial.normalizer import accounting_standard_origin
from app.financial.schemas import ClaimVerifyRequest, FinancialFact
from app.financial.store import DEFAULT_SNAPSHOT_PATH, FinancialFactStore
from app.financial.taxonomy import is_banking_company
from app.forecast_integrity.calendar import CALENDAR_VERSION
from app.forecast_integrity.store import ForecastAuditStore
from app.platform.schemas import (
    CapabilityState,
    CapabilityStatus,
    CompanyOverviewResponse,
    CoverageIndicators,
    DashboardCompanySummary,
    DashboardSummaryResponse,
    NumericClaim,
    ReportSection,
    ReproducibilityStatus,
    ResearchContext,
    UnifiedReportRequest,
    UnifiedResearchReport,
)
from app.research.index import IndiaResearchIndex
from app.research.registry import get_company, load_companies
from app.research.schemas import ResearchSearchRequest
from app.risk_intelligence.store import RiskAuditStore

PLATFORM_VERSION = "phase5.1-1.1.0"
REPORT_TEMPLATE_VERSION = "unified-dossier-v2"
REPORTS_DIR = Path(__file__).resolve().parents[2] / "evaluations" / "reports"
PHASE3_1_REPORT = REPORTS_DIR / "phase3_1_eval_report.json"
PHASE4_REPORT = REPORTS_DIR / "phase4_eval_report.json"
PHASE4_1_REPORT = REPORTS_DIR / "phase4_1_eval_report.json"
VERCEL_JSON_PATH = ROOT / "vercel.json"

_PLAIN_NUMBER_RE = re.compile(r"^-?\d+(\.\d+)?$")
_VOLATILE_HASH_KEYS = frozenset(
    {
        "calculated_at",
        "computed_at",
        "verified_at",
        "generated_at",
        "data_retrieved_at",
        "research_as_of_date",
        "research_id",
    }
)


def _strip_volatile(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_volatile(v) for k, v in obj.items() if k not in _VOLATILE_HASH_KEYS}
    if isinstance(obj, list):
        return [_strip_volatile(v) for v in obj]
    return obj


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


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


def _facts_content_sha256(facts: list[FinancialFact]) -> str:
    canonical_rows = sorted(
        [
            {
                "fact_id": f.fact_id,
                "company_id": f.company_id,
                "metric": f.normalized_metric,
                "fy": f.financial_year,
                "q": f.fiscal_quarter or "",
                "basis": f.consolidated_or_standalone,
                "raw": f.raw_value,
                "norm": str(f.normalized_value),
                "cur": f.currency,
                "unit": f.unit,
                "std": f.accounting_standard,
                "ver": f.version,
                "review": f.review_status,
                "hv": f.human_verified,
            }
            for f in facts
        ],
        key=lambda r: (r["fact_id"], r["ver"]),
    )
    return hashlib.sha256(_canonical_json(canonical_rows).encode("utf-8")).hexdigest()


def _safe_csv_cell(value: Any, *, allow_numeric: bool = False) -> str:
    s = "" if value is None else str(value)
    if allow_numeric and _PLAIN_NUMBER_RE.match(s.strip()):
        return s.strip()
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _forecast_snapshot(
    ticker: str,
    forecast_store: ForecastAuditStore | None,
    requested_run_ids: list[str] | None = None,
) -> tuple[dict[str, Any] | None, list[str], dict[str, str]]:
    status_map: dict[str, str] = {}
    if requested_run_ids:
        found: list[dict[str, Any]] = []
        missing: list[str] = []
        for rid in requested_run_ids:
            rec = forecast_store.get(rid) if forecast_store is not None else None
            if rec is not None:
                found.append(rec.model_dump(mode="json"))
                status_map[rid] = "retrievable"
            else:
                missing.append(rid)
                status_map[rid] = "unavailable"
        return (
            {
                "source": "forecast_audit_store",
                "requested_run_ids": requested_run_ids,
                "resolved_runs": found,
                "unavailable_run_ids": missing,
            },
            list(requested_run_ids),
            status_map,
        )

    if forecast_store is not None:
        latest = forecast_store.latest(ticker)
        if latest is not None:
            status_map[latest.run_id] = "retrievable"
            return (
                {
                    "source": "forecast_audit_store",
                    "latest_run": latest.model_dump(mode="json"),
                },
                [latest.run_id],
                status_map,
            )

    rep = _load_json_safe(PHASE3_1_REPORT)
    if rep:
        matches = [r for r in rep.get("results", []) if r.get("ticker") == ticker]
        if matches:
            snap_id = f"snapshot:phase3_1:{_file_sha12(PHASE3_1_REPORT)}"
            status_map[snap_id] = "snapshot_file"
            return (
                {
                    "source": "phase3_1_eval_report.json",
                    "generated_at": rep.get("generated_at"),
                    "calendar_version": rep.get("calendar_version", CALENDAR_VERSION),
                    "runs": matches,
                },
                [snap_id],
                status_map,
            )
    return None, [], status_map


def _risk_snapshot(
    ticker: str,
    risk_store: RiskAuditStore | None,
    requested_analysis_ids: list[str] | None = None,
) -> tuple[dict[str, Any] | None, list[str], dict[str, str]]:
    status_map: dict[str, str] = {}
    if requested_analysis_ids:
        resolved: list[dict[str, Any]] = []
        missing: list[str] = []
        for aid in requested_analysis_ids:
            rec = risk_store.get(aid) if risk_store is not None else None
            if rec is not None:
                resolved.append(rec)
                status_map[aid] = "retrievable"
            else:
                missing.append(aid)
                status_map[aid] = "unavailable"
        return (
            {
                "source": "risk_audit_store",
                "requested_analysis_ids": requested_analysis_ids,
                "resolved_analyses": resolved,
                "unavailable_analysis_ids": missing,
            },
            list(requested_analysis_ids),
            status_map,
        )

    attached_store_runs: list[dict[str, Any]] = []
    store_ids: list[str] = []
    if risk_store is not None:
        hits = risk_store.list_by_symbol(ticker, limit=2)
        for h in hits:
            attached_store_runs.append(h)
            store_ids.append(h["analysis_id"])
            status_map[h["analysis_id"]] = "retrievable"

    rep4 = _load_json_safe(PHASE4_REPORT)
    if rep4 and ticker in rep4.get("asset_risk", {}):
        snap_id = f"snapshot:phase4:{_file_sha12(PHASE4_REPORT)}"
        status_map[snap_id] = "snapshot_file"
        out: dict[str, Any] = {
            "source": "phase4_eval_report.json",
            "generated_at": rep4.get("generated_at"),
            "asset_risk": rep4["asset_risk"][ticker],
        }
        if attached_store_runs:
            out["linked_store_analyses"] = attached_store_runs
        rep41 = _load_json_safe(PHASE4_1_REPORT)
        if rep41 and ticker in {"RELIANCE", "HDFCBANK", "INFY", "TCS"}:
            snap41_id = f"snapshot:phase4_1:{_file_sha12(PHASE4_1_REPORT)}"
            status_map[snap41_id] = "snapshot_file"
            store_ids.append(snap41_id)
            out["portfolio_backtest_reference"] = {
                "note": "From 4-stock equal-weight + 10% cash reference portfolio (Phase 4.1).",
                "rebalancing_0pct_cash_10bps": rep41.get("rebalancing_0pct_cash_10bps", []),
                "var_es_backtests": rep41.get("var_es_backtests", {}),
            }
        return out, [snap_id, *store_ids], status_map

    if attached_store_runs:
        return (
            {
                "source": "risk_audit_store",
                "linked_store_analyses": attached_store_runs,
            },
            store_ids,
            status_map,
        )
    return None, [], status_map


def _has_market_history_snapshot(ticker: str) -> bool:
    rep4 = _load_json_safe(PHASE4_REPORT)
    if rep4 and ticker in rep4.get("asset_risk", {}):
        return True
    rep31 = _load_json_safe(PHASE3_1_REPORT)
    if rep31 and any(r.get("ticker") == ticker for r in rep31.get("results", [])):
        return True
    return False


def _formula_versions() -> dict[str, str]:
    return {fid: FORMULA_VERSION for fid in sorted(FORMULA_REGISTRY)}


def _build_indicators(
    *,
    ticker: str,
    is_bank: bool,
    extracted_docs_count: int,
    registered_docs_count: int,
    blocked_docs_count: int,
    facts: list[FinancialFact],
    fys: list[str],
    has_fc: bool,
    has_rk: bool,
) -> CoverageIndicators:
    if extracted_docs_count == 0:
        official_filings: CapabilityState = "INACCESSIBLE" if blocked_docs_count else "MISSING_DATA"
    elif extracted_docs_count < registered_docs_count:
        official_filings = "PARTIALLY_AVAILABLE"
    else:
        official_filings = "AVAILABLE"

    if not facts:
        fin_stmt: CapabilityState = "MISSING_DATA"
    elif len(facts) >= 20 and len(fys) >= 2:
        fin_stmt = "AVAILABLE"
    else:
        fin_stmt = "PARTIALLY_AVAILABLE"

    if not is_bank:
        banking_state: CapabilityState = "NOT_APPLICABLE"
    else:
        b_metrics = {f.normalized_metric for f in facts if f.statement_type == "banking"}
        if {
            "net_interest_income",
            "gross_npa",
            "capital_adequacy_ratio",
            "net_npa",
            "casa_ratio",
        } <= b_metrics:
            banking_state = "AVAILABLE"
        elif b_metrics:
            banking_state = "PARTIALLY_AVAILABLE"
        else:
            banking_state = "MISSING_DATA"

    prices_state: CapabilityState = (
        "AVAILABLE" if _has_market_history_snapshot(ticker) else "MISSING_DATA"
    )
    hv_count = sum(1 for f in facts if f.human_verified)
    if not facts:
        hv_state: CapabilityState = "MISSING_DATA"
    elif hv_count == len(facts):
        hv_state = "AVAILABLE"
    elif hv_count > 0:
        hv_state = "PARTIALLY_AVAILABLE"
    else:
        hv_state = "MISSING_DATA"

    return CoverageIndicators(
        official_filings=official_filings,
        financial_statements=fin_stmt,
        banking_metrics=banking_state,
        historical_prices=prices_state,
        forecast_validation="AVAILABLE" if has_fc else "MISSING_DATA",
        risk_analysis="AVAILABLE" if has_rk else "MISSING_DATA",
        human_reviewed_facts=hv_state,
    )


def get_runtime_capabilities() -> dict[str, Any]:
    """Audit actual local vs. serverless runtime capabilities without loading heavy ML weights."""

    def _has_pkg(mod: str) -> bool:
        try:
            return importlib.util.find_spec(mod) is not None
        except Exception:
            return False

    vercel_cfg = _load_json_safe(VERCEL_JSON_PATH) or {}
    include_files = (
        vercel_cfg.get("services", {})
        .get("api", {})
        .get("functions", {})
        .get("app/main.py", {})
        .get("includeFiles")
    )
    is_vercel = is_vercel_runtime()
    return {
        "runtime_environment": "vercel_serverless" if is_vercel else "local_python",
        "persistence_enabled": settings.persistence_enabled,
        "review_auth_mode": review_auth_mode(),
        "packages_available": {
            "faiss": _has_pkg("faiss"),
            "torch": _has_pkg("torch"),
            "sentence_transformers": _has_pkg("sentence_transformers"),
            "pypdf": _has_pkg("pypdf"),
        },
        "artifacts_present": {
            "rag_index_json": settings.rag_index_path.exists(),
            "facts_snapshot_json": DEFAULT_SNAPSHOT_PATH.exists(),
            "phase3_1_eval_report": PHASE3_1_REPORT.exists(),
            "phase4_eval_report": PHASE4_REPORT.exists(),
            "phase4_1_eval_report": PHASE4_1_REPORT.exists(),
        },
        "vercel_include_files": include_files,
        "serverless_limitations": [
            "Vercel filesystem is read-only; SQLite persistence is disabled when VERCEL=1.",
            "vercel.json packages only app/rag/data/**; India filings, FAISS binaries, and local SQLite DBs are local-only unless explicitly bundled.",
            "faiss-cpu, sentence-transformers, and pypdf live in optional dependency groups (not core Vercel dependencies).",
            "Yahoo Finance calls depend on live network egress and upstream availability.",
        ],
    }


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
    fc_data, fc_ids, fc_map = _forecast_snapshot(t_up, forecast_store)
    rk_data, rk_ids, rk_map = _risk_snapshot(t_up, risk_store)
    is_bank = is_banking_company(t_up, co.sector)
    ind = _build_indicators(
        ticker=t_up,
        is_bank=is_bank,
        extracted_docs_count=len(extracted_docs),
        registered_docs_count=len(docs),
        blocked_docs_count=len(blocked_docs),
        facts=facts,
        fys=fys,
        has_fc=fc_data is not None,
        has_rk=rk_data is not None,
    )

    clm_state: CapabilityState = "AVAILABLE" if len(facts) >= 4 else "MISSING_DATA"
    hv_count = sum(1 for f in facts if f.human_verified)
    capabilities = [
        CapabilityStatus(
            module="Evidence Intelligence (Phase 1)",
            state=ind.official_filings,
            summary=f"{len(extracted_docs)}/{len(docs)} manifest filings extracted.",
            coverage_detail={
                "extracted": len(extracted_docs),
                "registered": len(docs),
                "inaccessible": len(blocked_docs),
            },
        ),
        CapabilityStatus(
            module="Financial Intelligence (Phase 2/2.1)",
            state=ind.financial_statements,
            summary=f"{len(facts)} traceable facts ({hv_count} human-verified).",
            coverage_detail={
                "facts_count": len(facts),
                "human_verified": hv_count,
                "financial_years": fys,
                "standards": sorted({f.accounting_standard for f in facts}),
                "banking_metrics_state": ind.banking_metrics,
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
            state=ind.forecast_validation,
            summary=f"Walk-forward validation available ({len(fc_ids)} ref)."
            if fc_data
            else "No persisted forecast validation run yet.",
        ),
        CapabilityStatus(
            module="Risk Intelligence (Phase 4/4.1)",
            state=ind.risk_analysis,
            summary=f"5-year statistical risk & VaR/ES snapshot available ({len(rk_ids)} ref)."
            if rk_data
            else "No persisted risk analysis snapshot yet.",
        ),
        CapabilityStatus(
            module="Historical Market Prices",
            state=ind.historical_prices,
            summary=(
                "Historical price snapshot available (does NOT imply filing coverage)."
                if ind.historical_prices == "AVAILABLE"
                else "No historical price snapshot recorded."
            ),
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
    if is_bank and ind.banking_metrics != "AVAILABLE":
        notices.append(
            "Banking issuer has incomplete banking-specific metric coverage (check net_npa / casa_ratio)."
        )
    if facts and hv_count < len(facts):
        notices.append(
            f"{len(facts) - hv_count}/{len(facts)} financial facts are not yet human-verified."
        )

    upstream_status = {**fc_map, **rk_map}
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
        selected_document_ids=sorted(d.document_id for d in extracted_docs),
        source_manifest_version=f"manifest-{_file_sha12(research_idx.manifest_path)}",
        financial_fact_snapshot_version=f"facts-{_file_sha12(DEFAULT_SNAPSHOT_PATH)}",
        financial_fact_content_sha256=_facts_content_sha256(facts),
        forecast_run_ids=fc_ids,
        risk_analysis_ids=rk_ids,
        formula_versions=_formula_versions(),
        report_template_version=REPORT_TEMPLATE_VERSION,
        upstream_snapshot_status=upstream_status,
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


def build_dashboard_summary(
    *,
    research_idx: IndiaResearchIndex,
    fact_store: FinancialFactStore,
    forecast_store: ForecastAuditStore | None = None,
    risk_store: RiskAuditStore | None = None,
) -> DashboardSummaryResponse:
    """Build the 7-issuer coverage matrix with 7 distinct indicators and NO fabricated quality score."""
    items: list[DashboardCompanySummary] = []
    for co in load_companies():
        t_up = co.nse_symbol.upper()
        docs = [d for d in research_idx.documents if d.ticker.upper() == t_up]
        extracted = [
            d for d in docs if d.extraction_status in {"extracted", "partial_ocr_required"}
        ]
        blocked = [d for d in docs if d.extraction_status == "inaccessible"]
        facts = fact_store.query(ticker=t_up, include_quarters=True)
        fys = sorted({f.financial_year for f in facts})
        stds = sorted({f.accounting_standard for f in facts})
        origins = sorted({accounting_standard_origin(s) for s in stds})
        is_bank = is_banking_company(t_up, co.sector)
        fc_data, _, _ = _forecast_snapshot(t_up, forecast_store)
        rk_data, _, _ = _risk_snapshot(t_up, risk_store)
        ind = _build_indicators(
            ticker=t_up,
            is_bank=is_bank,
            extracted_docs_count=len(extracted),
            registered_docs_count=len(docs),
            blocked_docs_count=len(blocked),
            facts=facts,
            fys=fys,
            has_fc=fc_data is not None,
            has_rk=rk_data is not None,
        )
        hv_count = sum(1 for f in facts if f.human_verified)
        notices: list[str] = []
        if not extracted:
            notices.append("No official filings extracted; market prices do not replace filings.")
        if any(s.startswith("SEC_20F") for s in stds):
            notices.append("SEC Form 20-F provenance (distinct from domestic statutory filings).")
        if t_up == "TATAMOTORS_LEGACY":
            notices.append("Pre-demerger historical issuer (<= 2025-10-13).")
        elif t_up in {"TMPV", "TMCV"}:
            notices.append("Post-demerger successor issuer (predecessor: TATAMOTORS_LEGACY).")

        if not facts:
            q_reason = "Withheld: zero extracted financial facts."
        elif hv_count < len(facts):
            q_reason = f"Withheld: {hv_count}/{len(facts)} facts human-verified."
        else:
            q_reason = "Withheld by policy: report pillars are never collapsed into one score."

        items.append(
            DashboardCompanySummary(
                company_id=co.company_id,
                legal_issuer=co.legal_issuer,
                ticker=t_up,
                sector=co.sector,
                is_banking_issuer=is_bank,
                is_active=co.is_active,
                predecessor_company_id=co.predecessor_company_id,
                filings_extracted=len(extracted),
                filings_registered=len(docs),
                filings_inaccessible=len(blocked),
                facts_extracted=len(facts),
                human_verified_facts=hv_count,
                accounting_standards=stds,
                accounting_origins=origins,
                indicators=ind,
                overall_quality_score=None,
                quality_score_reason=q_reason,
                missing_data_notices=notices,
            )
        )

    return DashboardSummaryResponse(
        generated_at=datetime.now(timezone.utc).isoformat(),
        company_count=len(items),
        companies=items,
    )


def _extract_numeric_claims_for_section3(
    claim_results: list[dict[str, Any]],
    legal_issuer: str,
    fy: str,
    basis: str,
) -> list[NumericClaim]:
    out: list[NumericClaim] = []
    for i, c in enumerate(claim_results, start=1):
        if c.get("claimed_value") is not None:
            out.append(
                NumericClaim(
                    claim_id=f"S3-USR-{i}",
                    tag="USER_ASSUMPTION",
                    label=f"Claimed value ({c.get('metric') or 'claim'})",
                    value=str(c["claimed_value"]),
                    unit=c.get("unit") or "unspecified",
                    reporting_period=fy,
                    legal_issuer=legal_issuer,
                    basis=basis,
                    notes=f"Extracted from claim text: {c.get('claim', '')[:160]}",
                )
            )
        if c.get("calculated_value") is not None:
            cits = c.get("citations") or []
            cit0 = cits[0] if cits else {}
            out.append(
                NumericClaim(
                    claim_id=f"S3-CALC-{i}",
                    tag="CALCULATED_METRIC",
                    label=f"Verified value ({c.get('verdict')})",
                    value=str(c["calculated_value"]),
                    unit=c.get("unit") or "unspecified",
                    reporting_period=fy,
                    legal_issuer=legal_issuer,
                    basis=basis,
                    source_document_id=cit0.get("document_id"),
                    source_page=cit0.get("page"),
                    source_chunk_id=cit0.get("chunk_id"),
                    formula_id=c.get("formula_id"),
                    notes=c.get("explanation"),
                )
            )
    return out


def _extract_numeric_claims_for_forecast(
    fc_data: dict[str, Any] | None,
    legal_issuer: str,
) -> list[NumericClaim]:
    if not fc_data:
        return []
    out: list[NumericClaim] = []
    runs = fc_data.get("runs") or []
    if fc_data.get("latest_run"):
        runs = [fc_data["latest_run"]]
    if fc_data.get("resolved_runs"):
        runs = fc_data["resolved_runs"]
    for idx, r in enumerate(runs[:6], start=1):
        target = r.get("target", "target")
        horizon = r.get("horizon", "?")
        status = r.get("trust_status") or r.get("overall_trust_status") or "UNKNOWN"
        n_orig = r.get("evaluation_origins") or r.get("n_origins")
        if n_orig is not None:
            out.append(
                NumericClaim(
                    claim_id=f"S5-ORIG-{idx}",
                    tag="MODEL_ESTIMATE",
                    label=f"Forecast evaluation origins ({target}, h={horizon}d, {status})",
                    value=str(n_orig),
                    unit="origins",
                    legal_issuer=legal_issuer,
                    notes=f"source={fc_data.get('source')}",
                )
            )
        mae = r.get("best_model_mae") or r.get("baseline_mae")
        if mae is not None:
            out.append(
                NumericClaim(
                    claim_id=f"S5-MAE-{idx}",
                    tag="MODEL_ESTIMATE",
                    label=f"Out-of-sample MAE ({target}, h={horizon}d)",
                    value=str(mae),
                    unit="error",
                    legal_issuer=legal_issuer,
                    notes=f"status={status}",
                )
            )
    return out


def _extract_numeric_claims_for_risk(
    rk_data: dict[str, Any] | None,
    legal_issuer: str,
) -> list[NumericClaim]:
    if not rk_data:
        return []
    out: list[NumericClaim] = []
    ar = rk_data.get("asset_risk") or {}
    for key, label, unit in [
        ("annualized_volatility", "Annualized volatility", "fraction"),
        ("max_drawdown", "Maximum historical drawdown", "fraction"),
        ("var_95_1d", "Historical 95% 1-day VaR (loss)", "fraction"),
        ("cvar_95_1d", "Historical 95% 1-day CVaR / ES (loss)", "fraction"),
    ]:
        if ar.get(key) is not None:
            out.append(
                NumericClaim(
                    claim_id=f"S6-AR-{key}",
                    tag="MODEL_ESTIMATE",
                    label=label,
                    value=str(ar[key]),
                    unit=unit,
                    legal_issuer=legal_issuer,
                    notes="Historical empirical estimate; not a guarantee of future bounds.",
                )
            )
    pbr = rk_data.get("portfolio_backtest_reference") or {}
    reb_rows = pbr.get("rebalancing_0pct_cash_10bps") or []
    if reb_rows:
        r0 = reb_rows[0]
        if r0.get("transaction_cost_bps") is not None:
            out.append(
                NumericClaim(
                    claim_id="S6-COST-BPS",
                    tag="USER_ASSUMPTION",
                    label="Reference portfolio transaction cost assumption",
                    value=str(r0["transaction_cost_bps"]),
                    unit="bps",
                    legal_issuer=legal_issuer,
                    notes=pbr.get("note"),
                )
            )
    for idx, rec in enumerate(rk_data.get("resolved_analyses") or [], start=1):
        res = rec.get("result") or {}
        if res.get("portfolio_volatility_annualized") is not None:
            out.append(
                NumericClaim(
                    claim_id=f"S6-PORT-{idx}-VOL",
                    tag="MODEL_ESTIMATE",
                    label=f"Attached portfolio volatility ({rec.get('analysis_id')})",
                    value=str(res["portfolio_volatility_annualized"]),
                    unit="fraction",
                    legal_issuer=legal_issuer,
                    notes=f"symbols={','.join(rec.get('symbols', []))}",
                )
            )
        if res.get("cash_weight") is not None:
            out.append(
                NumericClaim(
                    claim_id=f"S6-PORT-{idx}-CASH",
                    tag="USER_ASSUMPTION",
                    label=f"Portfolio cash weight ({rec.get('analysis_id')})",
                    value=str(res["cash_weight"]),
                    unit="weight",
                    legal_issuer=legal_issuer,
                )
            )
        for sidx, sc in enumerate(res.get("hypothetical_scenarios") or [], start=1):
            if sc.get("portfolio_impact") is not None:
                out.append(
                    NumericClaim(
                        claim_id=f"S6-HYP-{idx}-{sidx}",
                        tag="HYPOTHETICAL_SCENARIO",
                        label=f"Hypothetical scenario: {sc.get('name', sidx)}",
                        value=str(sc["portfolio_impact"]),
                        unit="fraction",
                        legal_issuer=legal_issuer,
                        notes="Hypothetical shock assumption; not an empirical probability.",
                    )
                )
    return out


def render_report_markdown(report: UnifiedResearchReport) -> str:
    """Untruncated deterministic Markdown dossier renderer (zero LLM)."""
    c = report.context
    lines = [
        f"# FinQuant-AI Research Dossier — {c.legal_issuer} ({c.ticker})",
        "",
        f"- **Research ID:** `{report.research_id}`",
        f"- **Company ID:** `{c.company_id}` | **ISIN:** `{c.isin or 'N/A'}` | **Exchange:** `{c.exchange}`",
        f"- **As-of Date:** `{c.research_as_of_date}` | **Reporting Period:** `{c.reporting_period}`",
        f"- **Template Version:** `{c.report_template_version}` | **Config:** `{c.configuration_version}`",
        f"- **Overall Completeness:** `{report.overall_completeness}` | **Reproducibility:** `{report.reproducibility_status}`",
        "- **LLM Used:** `false` (₹0 recurring cost)",
        f"- **Content SHA-256 (canonical):** `{report.content_sha256}`",
        f"- **Report SHA-256 (envelope):** `{report.report_sha256}`",
        "",
        f"> {report.disclaimer}",
        "",
        "## Executive Summary",
        report.executive_summary,
        "",
    ]
    for sec in report.sections:
        lines.append(f"## Section {sec.number} — {sec.title} (`{sec.status}`)")
        if sec.upstream_snapshot_ids:
            lines.append(
                f"- **Upstream Snapshots:** {', '.join(f'`{x}`' for x in sec.upstream_snapshot_ids)}"
            )
        for w in sec.warnings:
            lines.append(f"- **Warning:** {w}")
        if sec.numeric_claims:
            lines.append("")
            lines.append(
                "| ID | Tag | Label | Value | Unit | Period | Basis | Standard | Source | Formula |"
            )
            lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
            for nc in sec.numeric_claims:
                src = nc.source_document_id or ""
                if nc.source_page is not None:
                    src = f"{src} p.{nc.source_page}"
                lines.append(
                    f"| `{nc.claim_id}` | `{nc.tag}` | {nc.label} | `{nc.value}` | "
                    f"{nc.unit}{f' {nc.currency}' if nc.currency else ''} | {nc.reporting_period or ''} | "
                    f"{nc.basis or ''} | {nc.accounting_standard or ''} | {src} | {nc.formula_id or ''} |"
                )
        if sec.key == "financial_evidence" and sec.data.get("key_citations"):
            lines.append("")
            lines.append("### Source Citations")
            for cit in sec.data["key_citations"]:
                url = cit.get("source_url") or ""
                lines.append(
                    f"- **`{cit.get('chunk_id')}`** ({cit.get('document_id')}, p.{cit.get('page')}, {cit.get('section')})"
                    + (f" — {url}" if url else "")
                )
                if cit.get("excerpt"):
                    lines.append(f"  > {cit['excerpt']}")
        lines.append("")
        lines.append("<details><summary>Structured Section Data (JSON)</summary>")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(sec.data, indent=2, ensure_ascii=False, default=str))
        lines.append("```")
        lines.append("</details>")
        lines.append("")
    return "\n".join(lines)


def render_report_csv(report: UnifiedResearchReport) -> str:
    """Safe CSV export of all tagged numeric claims and citations with provenance metadata."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "record_type",
            "research_id",
            "company_id",
            "legal_issuer",
            "ticker",
            "content_sha256",
            "report_sha256",
            "section",
            "claim_id_or_chunk_id",
            "tag",
            "label",
            "value",
            "unit",
            "currency",
            "reporting_period",
            "basis",
            "accounting_standard",
            "source_document_id",
            "source_page",
            "source_url",
            "formula_id",
            "notes_or_excerpt",
        ]
    )
    c = report.context
    for sec in report.sections:
        for nc in sec.numeric_claims:
            writer.writerow(
                [
                    "numeric_claim",
                    _safe_csv_cell(report.research_id),
                    _safe_csv_cell(c.company_id),
                    _safe_csv_cell(nc.legal_issuer),
                    _safe_csv_cell(c.ticker),
                    _safe_csv_cell(report.content_sha256),
                    _safe_csv_cell(report.report_sha256),
                    _safe_csv_cell(f"{sec.number}:{sec.key}"),
                    _safe_csv_cell(nc.claim_id),
                    _safe_csv_cell(nc.tag),
                    _safe_csv_cell(nc.label),
                    _safe_csv_cell(nc.value, allow_numeric=True),
                    _safe_csv_cell(nc.unit),
                    _safe_csv_cell(nc.currency),
                    _safe_csv_cell(nc.reporting_period),
                    _safe_csv_cell(nc.basis),
                    _safe_csv_cell(nc.accounting_standard),
                    _safe_csv_cell(nc.source_document_id),
                    _safe_csv_cell(nc.source_page, allow_numeric=True),
                    "",
                    _safe_csv_cell(nc.formula_id),
                    _safe_csv_cell(nc.notes),
                ]
            )
        if sec.key == "financial_evidence":
            for cit in sec.data.get("key_citations", []):
                writer.writerow(
                    [
                        "citation",
                        _safe_csv_cell(report.research_id),
                        _safe_csv_cell(c.company_id),
                        _safe_csv_cell(c.legal_issuer),
                        _safe_csv_cell(c.ticker),
                        _safe_csv_cell(report.content_sha256),
                        _safe_csv_cell(report.report_sha256),
                        _safe_csv_cell(f"{sec.number}:{sec.key}"),
                        _safe_csv_cell(cit.get("chunk_id")),
                        "SOURCE_CITATION",
                        _safe_csv_cell(cit.get("section")),
                        "",
                        "",
                        "",
                        _safe_csv_cell(c.reporting_period),
                        "",
                        "",
                        _safe_csv_cell(cit.get("document_id")),
                        _safe_csv_cell(cit.get("page"), allow_numeric=True),
                        _safe_csv_cell(cit.get("source_url")),
                        "",
                        _safe_csv_cell(cit.get("excerpt")),
                    ]
                )
    writer.writerow(
        [
            "disclaimer",
            _safe_csv_cell(report.research_id),
            _safe_csv_cell(c.company_id),
            _safe_csv_cell(c.legal_issuer),
            _safe_csv_cell(c.ticker),
            _safe_csv_cell(report.content_sha256),
            _safe_csv_cell(report.report_sha256),
            "governance",
            "",
            "NON_ADVISORY",
            "Disclaimer",
            "",
            "",
            "",
            _safe_csv_cell(c.reporting_period),
            "",
            "",
            "",
            "",
            "",
            "",
            _safe_csv_cell(report.disclaimer),
        ]
    )
    return buf.getvalue()


def render_report_html(report: UnifiedResearchReport) -> str:
    """Print-friendly standalone HTML dossier (browser Print-to-PDF ready; zero external assets)."""
    e = html.escape
    c = report.context
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        f"<title>FinQuant-AI Dossier — {e(c.legal_issuer)} ({e(c.ticker)})</title>",
        "<style>"
        "body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;color:#1f2328;line-height:1.45;font-size:13px}"
        "h1{margin-bottom:.25rem}h2{margin-top:1.5rem;border-bottom:1px solid #d0d7de;padding-bottom:.2rem}"
        ".meta{background:#f6f8fa;border:1px solid #d0d7de;border-radius:6px;padding:.75rem 1rem;margin:.75rem 0}"
        ".warn{color:#9a6700;margin:.25rem 0}.disc{border-left:4px solid #1f6feb;padding:.5rem .75rem;background:#f0f6fc;margin:.75rem 0}"
        "table{width:100%;border-collapse:collapse;margin:.5rem 0;font-size:12px}th,td{border:1px solid #d0d7de;padding:.35rem .45rem;text-align:left;vertical-align:top}th{background:#f6f8fa}"
        "pre{background:#f6f8fa;padding:.6rem;border-radius:4px;overflow:auto;white-space:pre-wrap;font-size:11px}"
        ".badge{display:inline-block;padding:.1rem .4rem;border-radius:4px;font-size:11px;font-weight:700;background:#eaeef2}"
        "@media print{body{margin:0;max-width:none;font-size:11px}pre{max-height:none;overflow:visible}.no-print{display:none}}"
        "</style></head><body>",
        "<div class='no-print' style='text-align:right'><button onclick='window.print()'>Print / Save as PDF</button></div>",
        f"<h1>FinQuant-AI Research Dossier — {e(c.legal_issuer)} ({e(c.ticker)})</h1>",
        "<div class='meta'>"
        f"<strong>Research ID:</strong> <code>{e(report.research_id)}</code> · "
        f"<strong>Company ID:</strong> <code>{e(c.company_id)}</code> · "
        f"<strong>ISIN:</strong> <code>{e(c.isin or 'N/A')}</code> · "
        f"<strong>Exchange:</strong> {e(c.exchange)}<br>"
        f"<strong>As-of:</strong> {e(c.research_as_of_date)} · "
        f"<strong>Reporting Period:</strong> {e(c.reporting_period)} · "
        f"<strong>Completeness:</strong> <span class='badge'>{e(report.overall_completeness)}</span> · "
        f"<strong>Reproducibility:</strong> <span class='badge'>{e(report.reproducibility_status)}</span><br>"
        f"<strong>Template:</strong> <code>{e(c.report_template_version)}</code> · "
        f"<strong>LLM Used:</strong> <code>false</code> (₹0 runtime cost)<br>"
        f"<strong>Content SHA-256:</strong> <code>{e(report.content_sha256)}</code><br>"
        f"<strong>Report SHA-256:</strong> <code>{e(report.report_sha256)}</code>"
        "</div>",
        f"<div class='disc'>{e(report.disclaimer)}</div>",
        f"<h2>Executive Summary</h2><p>{e(report.executive_summary)}</p>",
    ]
    for sec in report.sections:
        parts.append(
            f"<h2>Section {sec.number} — {e(sec.title)} <span class='badge'>{e(sec.status)}</span></h2>"
        )
        if sec.upstream_snapshot_ids:
            parts.append(
                "<p><strong>Upstream Snapshots:</strong> "
                + ", ".join(f"<code>{e(x)}</code>" for x in sec.upstream_snapshot_ids)
                + "</p>"
            )
        for w in sec.warnings:
            parts.append(f"<div class='warn'>Warning: {e(w)}</div>")
        if sec.numeric_claims:
            parts.append(
                "<table><thead><tr><th>Tag</th><th>Label</th><th>Value</th><th>Unit</th>"
                "<th>Period</th><th>Basis / Std</th><th>Source</th><th>Formula</th></tr></thead><tbody>"
            )
            for nc in sec.numeric_claims:
                src = nc.source_document_id or ""
                if nc.source_page is not None:
                    src = f"{src} p.{nc.source_page}"
                parts.append(
                    "<tr>"
                    f"<td><code>{e(nc.tag)}</code></td>"
                    f"<td>{e(nc.label)}</td>"
                    f"<td><code>{e(nc.value)}</code></td>"
                    f"<td>{e(nc.unit)}{' ' + e(nc.currency) if nc.currency else ''}</td>"
                    f"<td>{e(nc.reporting_period or '')}</td>"
                    f"<td>{e(nc.basis or '')} {e(nc.accounting_standard or '')}</td>"
                    f"<td>{e(src)}</td>"
                    f"<td><code>{e(nc.formula_id or '')}</code></td>"
                    "</tr>"
                )
            parts.append("</tbody></table>")
        if sec.key == "financial_evidence" and sec.data.get("key_citations"):
            parts.append("<h3>Source Citations</h3><ul>")
            for cit in sec.data["key_citations"]:
                url = cit.get("source_url") or ""
                safe_href = url if url.startswith(("https://", "http://")) else ""
                link_html = (
                    f" — <a href='{e(safe_href)}' target='_blank' rel='noreferrer'>{e(safe_href)}</a>"
                    if safe_href
                    else ""
                )
                parts.append(
                    f"<li><strong><code>{e(str(cit.get('chunk_id')))}</code></strong> "
                    f"({e(str(cit.get('document_id')))}, p.{e(str(cit.get('page')))}, "
                    f"{e(str(cit.get('section')))}){link_html}<br>"
                    f"<em>{e(str(cit.get('excerpt') or ''))}</em></li>"
                )
            parts.append("</ul>")
        parts.append(
            f"<pre>{e(json.dumps(sec.data, indent=2, ensure_ascii=False, default=str))}</pre>"
        )
    parts.append("</body></html>")
    return "".join(parts)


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
    extracted_docs = sorted(
        [d for d in docs if d.extraction_status in {"extracted", "partial_ocr_required"}],
        key=lambda d: d.document_id,
    )
    missing_docs = sorted(
        [d for d in docs if d.extraction_status not in {"extracted", "partial_ocr_required"}],
        key=lambda d: d.document_id,
    )
    facts = fact_store.query(ticker=t_up, include_quarters=True)
    facts_sha = _facts_content_sha256(facts)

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
        },
        warnings=[overview.identity_note] if overview.identity_note else [],
        upstream_snapshot_ids=[f"registry:{co.company_id}"],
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
        upstream_snapshot_ids=[
            overview.context.source_manifest_version,
            f"facts-content:{facts_sha[:12]}",
        ],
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
    s3_claims = _extract_numeric_claims_for_section3(
        claim_results, co.legal_issuer, req.financial_year, req.basis
    )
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
        numeric_claims=s3_claims,
        upstream_snapshot_ids=[it["document_id"] for it in ev_items],
    )

    # Section 4 — Fundamental Analysis (deterministic Decimal metrics + tagged claims!)
    def _ff(metric: str, fy: str) -> FinancialFact | None:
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
    s4_claims: list[NumericClaim] = []
    seen_fact_ids: set[str] = set()

    def _tag_fact(f: FinancialFact) -> None:
        if f.fact_id in seen_fact_ids:
            return
        seen_fact_ids.add(f.fact_id)
        s4_claims.append(
            NumericClaim(
                claim_id=f"S4-SRC-{f.fact_id}",
                tag="SOURCE_FACT",
                label=f"{f.normalized_metric} (raw)",
                value=str(f.raw_value),
                unit=f.unit,
                currency=f.currency,
                reporting_period=f.financial_year,
                legal_issuer=f.legal_issuer,
                basis=f.consolidated_or_standalone,
                accounting_standard=f.accounting_standard,
                source_document_id=f.document_id,
                source_page=f.source_page,
                source_chunk_id=f.source_chunk_id,
                notes=f"Original line item: {f.original_line_item}",
            )
        )
        s4_claims.append(
            NumericClaim(
                claim_id=f"S4-NRM-{f.fact_id}",
                tag="NORMALIZED_FACT",
                label=f"{f.normalized_metric} (normalized)",
                value=str(f.normalized_value),
                unit=f.unit,
                currency=f.currency,
                reporting_period=f.financial_year,
                legal_issuer=f.legal_issuer,
                basis=f.consolidated_or_standalone,
                accounting_standard=f.accounting_standard,
                source_document_id=f.document_id,
                source_page=f.source_page,
                source_chunk_id=f.source_chunk_id,
            )
        )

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
        res_m = None
        if kind == "growth":
            a, b = _ff(m1, req.financial_year), _ff(m1, req.comparison_year)
            if a and b:
                _tag_fact(a)
                _tag_fact(b)
                res_m = compute_growth_rate(fid, a, b)
        elif kind in {"ratio", "ratio_pct"} and m2:
            a, b = _ff(m1, req.financial_year), _ff(m2, req.financial_year)
            if a and b:
                _tag_fact(a)
                _tag_fact(b)
                res_m = compute_ratio(fid, a, b, as_percent=(kind == "ratio_pct"))
        elif kind == "fcf" and m2:
            a, b = _ff(m1, req.financial_year), _ff(m2, req.financial_year)
            if a and b:
                _tag_fact(a)
                _tag_fact(b)
                res_m = compute_free_cash_flow(a, b)
        if res_m is not None:
            metrics_out.append(res_m.model_dump(mode="json"))
            if res_m.value is not None:
                c0 = res_m.citations[0] if res_m.citations else None
                s4_claims.append(
                    NumericClaim(
                        claim_id=f"S4-MET-{fid}",
                        tag="CALCULATED_METRIC",
                        label=fid,
                        value=str(res_m.value),
                        unit=res_m.unit,
                        currency=None
                        if res_m.unit in {"percent", "ratio"}
                        else (
                            c0.ticker
                            and next(
                                (f.currency for f in facts if f.document_id == c0.document_id), None
                            )
                        ),
                        reporting_period=req.financial_year,
                        legal_issuer=co.legal_issuer,
                        basis=req.basis,
                        accounting_standard=stds[0] if len(stds) == 1 else None,
                        source_document_id=c0.document_id if c0 else None,
                        source_page=c0.page if c0 else None,
                        source_chunk_id=c0.chunk_id if c0 else None,
                        formula_id=fid,
                        notes=res_m.formula_expression,
                    )
                )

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
        numeric_claims=s4_claims,
        upstream_snapshot_ids=[f"facts-content:{facts_sha[:12]}"],
    )

    # Section 5 — Forecast Integrity
    fc_data, fc_ids, fc_map = _forecast_snapshot(
        t_up, forecast_store, requested_run_ids=req.forecast_run_ids or None
    )
    fc_warns = [
        "NO_DEMONSTRATED_EDGE is a valid statistical finding, NOT a negative investment rating."
    ]
    if fc_data and fc_data.get("unavailable_run_ids"):
        fc_warns.append(
            f"Requested forecast run ID(s) unavailable in audit store: {', '.join(fc_data['unavailable_run_ids'])}"
        )
    s5_status: CapabilityState = (
        "PARTIALLY_AVAILABLE"
        if (fc_data and fc_data.get("unavailable_run_ids"))
        else ("AVAILABLE" if fc_data else "MISSING_DATA")
    )
    s5 = ReportSection(
        number=5,
        key="forecast_integrity",
        title="Forecast Integrity & Out-of-Sample Validation",
        status=s5_status,
        data=fc_data or {"note": "No persisted forecast validation run for this issuer."},
        warnings=fc_warns,
        numeric_claims=_extract_numeric_claims_for_forecast(fc_data, co.legal_issuer),
        upstream_snapshot_ids=fc_ids,
    )

    # Section 6 — Risk Analysis (now properly wired to risk_store + portfolio runs!)
    rk_data, rk_ids, rk_map = _risk_snapshot(
        t_up, risk_store, requested_analysis_ids=req.risk_analysis_ids or None
    )
    rk_warns = [
        "Historical volatility, drawdown, VaR, and CVaR do NOT guarantee future maximum loss bounds."
    ]
    if rk_data and rk_data.get("unavailable_analysis_ids"):
        rk_warns.append(
            f"Requested risk analysis ID(s) unavailable in audit store: {', '.join(rk_data['unavailable_analysis_ids'])}"
        )
    s6_status: CapabilityState = (
        "PARTIALLY_AVAILABLE"
        if (rk_data and rk_data.get("unavailable_analysis_ids"))
        else ("AVAILABLE" if rk_data else "MISSING_DATA")
    )
    s6 = ReportSection(
        number=6,
        key="risk_analysis",
        title="Statistical Risk, Drawdowns & Backtesting",
        status=s6_status,
        data=rk_data or {"note": "No persisted statistical risk snapshot for this issuer."},
        warnings=rk_warns,
        numeric_claims=_extract_numeric_claims_for_risk(rk_data, co.legal_issuer),
        upstream_snapshot_ids=rk_ids,
    )

    # Section 7 — Missing Evidence & Limitations
    missing_items = list(overview.missing_data_notices)
    s7_warnings: list[str] = []
    report_persisted = not is_vercel_runtime()
    if not report_persisted:
        s7_warnings.append(
            "Report persistence is disabled on Vercel serverless; download Markdown/JSON/CSV to retain this report."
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
            "report_persisted": report_persisted,
            "governance_note": (
                "FinQuant-AI separates evidence, accounting facts, statistical forecast validation, "
                "and market risk rather than collapsing them into an unexplained black-box score."
            ),
        },
        warnings=s7_warnings,
    )

    # Section 8 — Provenance & Reproducibility
    upstream_status = {
        overview.context.source_manifest_version: "snapshot_file",
        f"facts-content:{facts_sha[:12]}": "computed_from_active_store",
        **fc_map,
        **rk_map,
    }
    ctx = overview.context.model_copy(
        update={
            "research_id": f"RPT-{t_up}-{uuid.uuid4().hex[:8]}",
            "financial_fact_content_sha256": facts_sha,
            "forecast_run_ids": fc_ids,
            "risk_analysis_ids": rk_ids,
            "formula_versions": _formula_versions(),
            "report_template_version": REPORT_TEMPLATE_VERSION,
            "upstream_snapshot_status": upstream_status,
            "configuration_version": PLATFORM_VERSION,
        }
    )
    s8 = ReportSection(
        number=8,
        key="provenance_audit",
        title="Provenance & Reproducibility Audit Trail",
        status="AVAILABLE",
        data={
            "company_id": ctx.company_id,
            "ticker": ctx.ticker,
            "reporting_period": ctx.reporting_period,
            "selected_document_ids": ctx.selected_document_ids,
            "source_manifest_version": ctx.source_manifest_version,
            "financial_fact_snapshot_version": ctx.financial_fact_snapshot_version,
            "financial_fact_content_sha256": ctx.financial_fact_content_sha256,
            "forecast_run_ids": ctx.forecast_run_ids,
            "risk_analysis_ids": ctx.risk_analysis_ids,
            "formula_versions": ctx.formula_versions,
            "report_template_version": ctx.report_template_version,
            "configuration_version": ctx.configuration_version,
            "upstream_snapshot_status": ctx.upstream_snapshot_status,
            "report_persisted": report_persisted,
        },
        upstream_snapshot_ids=sorted(upstream_status.keys()),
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

    if any(v == "unavailable" for v in upstream_status.values()):
        repro_status: ReproducibilityStatus = "UNAVAILABLE"
    elif overall == "AVAILABLE":
        repro_status = "SNAPSHOT_VERIFIED"
    else:
        repro_status = "PARTIALLY_REPRODUCIBLE"

    # Canonical content SHA-256: EXCLUDES volatile research_id, data_retrieved_at, research_as_of_date, generated_at!
    canonical_payload = _canonical_json(
        {
            "company_id": ctx.company_id,
            "ticker": ctx.ticker,
            "reporting_period": ctx.reporting_period,
            "selected_document_ids": ctx.selected_document_ids,
            "source_manifest_version": ctx.source_manifest_version,
            "financial_fact_content_sha256": ctx.financial_fact_content_sha256,
            "forecast_run_ids": ctx.forecast_run_ids,
            "risk_analysis_ids": ctx.risk_analysis_ids,
            "formula_versions": ctx.formula_versions,
            "report_template_version": ctx.report_template_version,
            "configuration_version": ctx.configuration_version,
            "overall": overall,
            "sections": [
                {
                    "number": s.number,
                    "key": s.key,
                    "status": s.status,
                    "data": _strip_volatile(s.data),
                    "warnings": s.warnings,
                    "numeric_claims": [nc.model_dump(mode="json") for nc in s.numeric_claims],
                    "upstream_snapshot_ids": s.upstream_snapshot_ids,
                }
                for s in sections
            ],
        }
    )
    content_sha = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()

    # Envelope SHA-256 binds the canonical content hash to the full ResearchContext & timestamp
    envelope_sha = hashlib.sha256(
        _canonical_json(
            {"context": ctx.model_dump(mode="json"), "content_sha256": content_sha}
        ).encode("utf-8")
    ).hexdigest()

    all_claims = [nc for s in sections for nc in s.numeric_claims]
    exec_summary = (
        f"{co.legal_issuer} ({t_up}) — {len(extracted_docs)}/{len(docs)} filings indexed, "
        f"{len(facts)} structured financial facts ({len(metrics_out)} deterministic metrics computed for "
        f"{req.financial_year}/{req.basis}). Forecast validation: {s5.status}. Risk snapshot: {s6.status}. "
        f"Tagged numeric claims: {len(all_claims)}. Overall completeness: {overall}. No LLM invoked (₹0 recurring cost)."
    )

    report = UnifiedResearchReport(
        research_id=ctx.research_id,
        report_sha256=envelope_sha,
        content_sha256=content_sha,
        reproducibility_status=repro_status,
        context=ctx,
        executive_summary=exec_summary,
        overall_completeness=overall,
        sections=sections,
        all_numeric_claims=all_claims,
        markdown="",
        llm_used=False,
        generated_at=now_iso,
    )
    report.markdown = render_report_markdown(report)
    return report
