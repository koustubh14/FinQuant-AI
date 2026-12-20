"""Typed FastAPI router for Phase 2 Financial Intelligence & Deterministic Claim Verification."""

import hmac
import os
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response

from app.core.config import is_vercel_runtime
from app.financial.claims import verify_claim
from app.financial.formulas import (
    BANKING_ONLY_FORMULAS,
    FORMULA_REGISTRY,
    INDUSTRIAL_ONLY_FORMULAS,
    check_formula_applicability,
    compute_free_cash_flow,
    compute_growth_rate,
    compute_ratio,
    synthesize_total_borrowings,
)
from app.financial.normalizer import (
    accounting_standard_origin,
    check_comparability,
    to_base_currency,
)
from app.financial.schemas import (
    ClaimVerifyRequest,
    ClaimVerifyResponse,
    ComputedMetric,
    CoverageResponse,
    FactReviewRecord,
    FactReviewRequest,
    FinancialCalculateRequest,
    FinancialCompareRequest,
    FinancialCompareResponse,
    FinancialFact,
    StatementResponse,
    StatementRow,
    StatementType,
)
from app.financial.store import DEFAULT_SNAPSHOT_PATH, DEFAULT_SQLITE_PATH, FinancialFactStore
from app.financial.taxonomy import METRIC_DEFINITIONS, get_metric_definition, is_banking_company
from app.research.api import research_index
from app.research.registry import get_company

router = APIRouter(prefix="/api", tags=["financial-intelligence"])


@lru_cache
def get_fact_store() -> FinancialFactStore:
    sqlite_path = None if is_vercel_runtime() else DEFAULT_SQLITE_PATH
    s = FinancialFactStore(sqlite_path=sqlite_path, snapshot_path=DEFAULT_SNAPSHOT_PATH)
    if not s.all_facts():
        s.load_snapshot()
    return s


def _find_annual_fact(
    store: FinancialFactStore,
    ticker: str,
    metric: str,
    fy: str,
    basis: str,
    fiscal_quarter: str | None = None,
) -> FinancialFact | None:
    hits = store.query(
        ticker=ticker,
        metric=metric,
        financial_year=fy,
        fiscal_quarter=fiscal_quarter,
        basis=basis,
        include_quarters=(fiscal_quarter is not None),
    )
    if hits:
        return hits[0]
    if metric == "total_borrowings" and fiscal_quarter is None:
        lt = _find_annual_fact(store, ticker, "long_term_borrowings", fy, basis)
        st = _find_annual_fact(store, ticker, "short_term_borrowings", fy, basis)
        return synthesize_total_borrowings(lt, st)
    return None


@router.get("/financial/facts/{ticker}")
def list_financial_facts(
    ticker: str,
    statement_type: StatementType | None = None,
    metric: str | None = None,
    financial_year: str | None = None,
    basis: Literal["consolidated", "standalone", "all"] = "all",
    include_quarters: bool = True,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    store: FinancialFactStore = Depends(get_fact_store),
):
    facts = store.query(
        ticker=ticker.upper(),
        statement_type=statement_type,
        metric=metric,
        financial_year=financial_year,
        basis=basis,
        include_quarters=include_quarters,
    )
    return {
        "ticker": ticker.upper(),
        "total": len(facts),
        "limit": limit,
        "offset": offset,
        "facts": [f.model_dump(mode="json") for f in facts[offset : offset + limit]],
    }


@router.get("/financial/statements/{ticker}", response_model=StatementResponse)
def get_financial_statement(
    ticker: str,
    statement_type: StatementType = "income_statement",
    basis: Literal["consolidated", "standalone", "all"] = "consolidated",
    include_quarters: bool = False,
    store: FinancialFactStore = Depends(get_fact_store),
):
    t_up = ticker.upper()
    co = get_company(t_up)
    if co is None:
        raise HTTPException(status_code=404, detail=f"Unknown issuer ticker: {t_up}")
    is_bank = is_banking_company(t_up, co.sector)
    facts = store.query(
        ticker=t_up,
        statement_type=statement_type,
        basis=basis,
        include_quarters=include_quarters,
    )
    warnings: list[str] = []
    if statement_type == "banking" and not is_bank:
        warnings.append(
            f"{t_up} is not classified as a banking issuer; banking-specific metrics do not apply."
        )
    if not facts:
        warnings.append(f"No {basis} {statement_type} facts extracted for {t_up}.")
        return StatementResponse(
            ticker=t_up,
            company_id=co.company_id,
            legal_issuer=co.legal_issuer,
            statement_type=statement_type,
            basis=basis if basis != "all" else "consolidated",
            periods=[],
            warnings=warnings,
            is_banking_issuer=is_bank,
        )

    periods = sorted(
        {f.financial_year + (f" {f.fiscal_quarter}" if f.fiscal_quarter else "") for f in facts}
    )
    by_metric: dict[str, list[FinancialFact]] = {}
    for f in facts:
        by_metric.setdefault(f.normalized_metric, []).append(f)

    rows: list[StatementRow] = []
    for metric_key, mfacts in by_metric.items():
        defn = get_metric_definition(metric_key)
        sample = mfacts[-1]
        p_vals: dict[str, str] = {}
        p_raw: dict[str, str] = {}
        f_ids: dict[str, str] = {}
        s_pages: dict[str, int | None] = {}
        for f in mfacts:
            pkey = f.financial_year + (f" {f.fiscal_quarter}" if f.fiscal_quarter else "")
            p_vals[pkey] = str(f.normalized_value)
            p_raw[pkey] = f.raw_value
            f_ids[pkey] = f.fact_id
            s_pages[pkey] = f.source_page
        rows.append(
            StatementRow(
                normalized_metric=metric_key,
                display_name=defn.display_name if defn else metric_key,
                original_line_item=sample.original_line_item,
                period_values=p_vals,
                period_raw_values=p_raw,
                currency=sample.currency,
                unit=sample.unit,
                accounting_standard=sample.accounting_standard,
                audit_status=sample.audit_status,
                fact_ids=f_ids,
                source_pages=s_pages,
            )
        )

    return StatementResponse(
        ticker=t_up,
        company_id=co.company_id,
        legal_issuer=co.legal_issuer,
        statement_type=statement_type,
        basis=basis if basis != "all" else "consolidated",
        periods=periods,
        currency=facts[0].currency,
        unit=facts[0].unit,
        accounting_standards=sorted({f.accounting_standard for f in facts}),
        rows=rows,
        warnings=warnings,
        is_banking_issuer=is_bank,
    )


@router.get("/financial/metrics/{ticker}")
def get_computed_metrics(
    ticker: str,
    financial_year: str = "FY2025-26",
    comparison_year: str | None = "FY2024-25",
    basis: Literal["consolidated", "standalone"] = "consolidated",
    store: FinancialFactStore = Depends(get_fact_store),
):
    """Compute all applicable deterministic metrics for a company & period."""
    t_up = ticker.upper()
    co = get_company(t_up)
    if co is None:
        raise HTTPException(status_code=404, detail=f"Unknown issuer ticker: {t_up}")
    is_bank = is_banking_company(t_up, co.sector)
    computed: list[ComputedMetric] = []
    warnings: list[str] = []

    def try_growth(fid: str, metric: str):
        if not comparison_year:
            return
        cur = _find_annual_fact(store, t_up, metric, financial_year, basis)
        prev = _find_annual_fact(store, t_up, metric, comparison_year, basis)
        if cur and prev:
            computed.append(compute_growth_rate(fid, cur, prev))

    def try_ratio(fid: str, num_m: str, den_m: str, as_pct: bool):
        num = _find_annual_fact(store, t_up, num_m, financial_year, basis)
        den = _find_annual_fact(store, t_up, den_m, financial_year, basis)
        if num and den:
            computed.append(compute_ratio(fid, num, den, as_percent=as_pct))

    try_growth("revenue_growth", "revenue_from_operations")
    try_growth("pat_growth", "profit_after_tax")
    try_ratio("operating_margin", "ebit", "revenue_from_operations", True)
    try_ratio("net_profit_margin", "profit_after_tax", "revenue_from_operations", True)

    if is_bank:
        try_growth("nii_growth", "net_interest_income")
        try_growth("deposits_growth", "deposits")
        try_growth("advances_growth", "advances")
        try_ratio("credit_to_deposit_ratio", "advances", "deposits", True)
        warnings.append(
            "Industrial leverage/liquidity ratios (Debt-to-Equity, Current Ratio, Free Cash Flow) are "
            "classified NOT_APPLICABLE for banking issuers because customer deposits and statutory capital "
            "govern bank balance sheets."
        )
    else:
        try_growth("debt_growth", "total_borrowings")
        try_ratio("debt_to_equity", "total_borrowings", "total_equity", False)
        try_ratio("current_ratio", "current_assets", "current_liabilities", False)
        cfo = _find_annual_fact(store, t_up, "operating_cash_flow", financial_year, basis)
        capex = _find_annual_fact(store, t_up, "capital_expenditure", financial_year, basis)
        if cfo and capex:
            computed.append(compute_free_cash_flow(cfo, capex))

    if not computed:
        warnings.append(f"No computable metrics available for {t_up} ({financial_year}, {basis}).")

    return {
        "ticker": t_up,
        "financial_year": financial_year,
        "comparison_year": comparison_year,
        "basis": basis,
        "is_banking_issuer": is_bank,
        "metrics_count": len(computed),
        "metrics": [m.model_dump(mode="json") for m in computed],
        "warnings": warnings,
        "llm_used": False,
    }


@router.post("/financial/compare", response_model=FinancialCompareResponse)
def compare_financial_metric(
    req: FinancialCompareRequest,
    store: FinancialFactStore = Depends(get_fact_store),
):
    cur = _find_annual_fact(store, req.ticker, req.metric, req.current_period, req.basis)
    prev = _find_annual_fact(store, req.ticker, req.metric, req.previous_period, req.basis)
    if not cur or not prev:
        from app.financial.schemas import ComparabilityCheck

        return FinancialCompareResponse(
            ticker=req.ticker,
            metric=req.metric,
            current_period=req.current_period,
            previous_period=req.previous_period,
            basis=req.basis,
            comparability=ComparabilityCheck(
                comparable=False,
                reasons=[
                    f"Missing data: {req.current_period}={'found' if cur else 'missing'}, "
                    f"{req.previous_period}={'found' if prev else 'missing'}."
                ],
            ),
            current_fact=cur,
            previous_fact=prev,
            warnings=["Insufficient facts for deterministic comparison."],
        )

    cmp = check_comparability(
        cur, prev, allow_corporate_action_lineage=req.allow_corporate_action_lineage
    )
    abs_chg = None
    pct_chg = None
    formula = None
    if cmp.comparable:
        cur_b = to_base_currency(cur.normalized_value, cur.unit)
        prev_b = to_base_currency(prev.normalized_value, prev.unit)
        abs_val = (cur_b - prev_b) / cur.scale
        abs_chg = str(round(abs_val, 2))
        if prev_b != 0 and prev_b > 0:
            pct_val = ((cur_b / prev_b) - 1) * 100
            pct_chg = str(round(pct_val, 2))
        formula = "((Current / Previous) - 1) × 100"

    return FinancialCompareResponse(
        ticker=req.ticker,
        metric=req.metric,
        current_period=req.current_period,
        previous_period=req.previous_period,
        basis=req.basis,
        comparability=cmp,
        current_fact=cur,
        previous_fact=prev,
        absolute_change=abs_chg,
        percent_change=pct_chg,
        unit=cur.unit,
        formula=formula,
        warnings=cmp.warnings,
    )


@router.post("/financial/calculate")
def calculate_formula(
    req: FinancialCalculateRequest,
    store: FinancialFactStore = Depends(get_fact_store),
):
    if req.formula_id not in FORMULA_REGISTRY:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported formula_id '{req.formula_id}'. Available: {sorted(FORMULA_REGISTRY)}",
        )
    fid = req.formula_id
    co = get_company(req.ticker)
    is_bank = is_banking_company(req.ticker, co.sector if co else None)
    applicable, na_msg = check_formula_applicability(fid, is_bank=is_bank)
    if not applicable:
        return {
            "status": "NOT_APPLICABLE",
            "formula_id": fid,
            "ticker": req.ticker,
            "is_banking_issuer": is_bank,
            "value": None,
            "reason": na_msg,
        }
    growth_map = {
        "revenue_growth": "revenue_from_operations",
        "pat_growth": "profit_after_tax",
        "nii_growth": "net_interest_income",
        "deposits_growth": "deposits",
        "advances_growth": "advances",
        "debt_growth": "total_borrowings",
    }
    ratio_map = {
        "operating_margin": ("ebit", "revenue_from_operations", True),
        "net_profit_margin": ("profit_after_tax", "revenue_from_operations", True),
        "debt_to_equity": ("total_borrowings", "total_equity", False),
        "current_ratio": ("current_assets", "current_liabilities", False),
        "ebitda_margin": ("ebitda", "revenue_from_operations", True),
        "credit_to_deposit_ratio": ("advances", "deposits", True),
    }

    if fid in growth_map:
        if not req.comparison_year:
            raise HTTPException(status_code=400, detail=f"{fid} requires comparison_year.")
        cur = _find_annual_fact(
            store, req.ticker, growth_map[fid], req.financial_year, req.basis, req.fiscal_quarter
        )
        prev = _find_annual_fact(
            store, req.ticker, growth_map[fid], req.comparison_year, req.basis, req.fiscal_quarter
        )
        if not cur or not prev:
            raise HTTPException(status_code=404, detail=f"Missing facts for {fid} on {req.ticker}.")
        return compute_growth_rate(fid, cur, prev).model_dump(mode="json")

    if fid in ratio_map:
        num_m, den_m, is_pct = ratio_map[fid]
        num = _find_annual_fact(
            store, req.ticker, num_m, req.financial_year, req.basis, req.fiscal_quarter
        )
        den = _find_annual_fact(
            store, req.ticker, den_m, req.financial_year, req.basis, req.fiscal_quarter
        )
        if not num or not den:
            raise HTTPException(
                status_code=404, detail=f"Missing component facts for {fid} on {req.ticker}."
            )
        return compute_ratio(fid, num, den, as_percent=is_pct).model_dump(mode="json")

    cfo = _find_annual_fact(
        store, req.ticker, "operating_cash_flow", req.financial_year, req.basis, req.fiscal_quarter
    )
    capex = _find_annual_fact(
        store, req.ticker, "capital_expenditure", req.financial_year, req.basis, req.fiscal_quarter
    )
    if not cfo or not capex:
        raise HTTPException(
            status_code=404,
            detail=f"Missing CFO/CapEx facts for {req.ticker} {req.financial_year}.",
        )
    return compute_free_cash_flow(cfo, capex).model_dump(mode="json")


@router.post("/claims/verify", response_model=ClaimVerifyResponse)
def verify_financial_claim(
    req: ClaimVerifyRequest,
    store: FinancialFactStore = Depends(get_fact_store),
):
    return verify_claim(req, store)


# --- Phase 2.1: Human Fact Review & Immutable Audit Trail ---


def _configured_review_key() -> str:
    return (os.getenv("FINQUANT_REVIEW_API_KEY") or "").strip()


def review_auth_mode() -> Literal["disabled", "token_protected", "development_unauthenticated"]:
    """Single source of truth for human fact-review write authentication mode."""
    if _configured_review_key():
        return "token_protected"
    if is_vercel_runtime():
        return "disabled"
    return "development_unauthenticated"


def review_auth_notice(mode: str) -> str:
    if mode == "disabled":
        return (
            "Human review submissions are disabled on this deployment. "
            "Review data is available in read-only mode."
        )
    if mode == "token_protected":
        return (
            "Human review submissions require an authorized API client. "
            "The browser interface is read-only."
        )
    return (
        "Restricted development functionality: unauthenticated review submissions "
        "are enabled for local development only."
    )


def review_write_enabled(mode: str) -> bool:
    return mode == "development_unauthenticated"


def _review_auth_mode() -> str:
    return review_auth_mode()


@router.get("/financial/review/queue")
def get_review_queue(
    ticker: str | None = None,
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    store: FinancialFactStore = Depends(get_fact_store),
):
    """Return facts paired with exact source chunk excerpt for human verification."""
    facts = store.query(ticker=ticker.upper() if ticker else None, include_quarters=True)
    if status:
        facts = [f for f in facts if f.review_status == status]
    idx = research_index()
    items = []
    for f in facts[:limit]:
        chunk = idx.chunk_by_id.get(f.source_chunk_id) if f.source_chunk_id else None
        items.append(
            {
                **f.model_dump(mode="json"),
                "accounting_origin": accounting_standard_origin(f.accounting_standard),
                "supporting_passage": (chunk.text[:700] if chunk else f.notes),
                "table_or_section": f.table_title or f.source_section,
            }
        )
    auth_mode = review_auth_mode()
    return {
        "total": len(facts),
        "returned": len(items),
        "human_verified_count": sum(1 for f in facts if f.human_verified),
        "flagged_count": sum(
            1
            for f in facts
            if f.review_status
            in {"human_rejected", "flagged_ambiguous_unit", "flagged_incorrect_period"}
        ),
        "auth_mode": auth_mode,
        "auth_notice": review_auth_notice(auth_mode),
        "write_enabled": review_write_enabled(auth_mode),
        "items": items,
    }


@router.post("/financial/facts/{fact_id}/review", response_model=FactReviewRecord)
def submit_fact_review(
    fact_id: str,
    req: FactReviewRequest,
    response: Response,
    x_review_key: str | None = Header(default=None, alias="X-Review-Key"),
    store: FinancialFactStore = Depends(get_fact_store),
):
    """Record an immutable human review decision WITHOUT overwriting raw extracted data."""
    mode = review_auth_mode()
    if mode == "disabled":
        raise HTTPException(
            status_code=503,
            detail=review_auth_notice(mode),
            headers={"X-FinQuant-Review-Mode": "disabled"},
        )
    if mode == "token_protected":
        expected_key = _configured_review_key()
        if not x_review_key or not hmac.compare_digest(x_review_key, expected_key):
            raise HTTPException(
                status_code=401,
                detail="Unauthorized review submission: valid X-Review-Key header required.",
                headers={"X-FinQuant-Review-Mode": "token-protected"},
            )
        response.headers["X-FinQuant-Review-Mode"] = "token-protected"
    else:
        response.headers["X-FinQuant-Review-Mode"] = "development-unauthenticated"
    if req.action == "correct_value" and not req.corrected_raw_value:
        raise HTTPException(status_code=400, detail="correct_value requires corrected_raw_value.")
    if req.action == "correct_metric" and not req.corrected_metric:
        raise HTTPException(status_code=400, detail="correct_metric requires corrected_metric.")
    record = store.record_human_review(fact_id, req)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Fact ID not found: {fact_id}")
    return record


@router.get("/financial/facts/{fact_id}/reviews")
def get_fact_reviews(
    fact_id: str,
    store: FinancialFactStore = Depends(get_fact_store),
):
    return {
        "fact_id": fact_id,
        "reviews": [r.model_dump(mode="json") for r in store.list_reviews(fact_id)],
    }


@router.get("/financial/audit")
def get_audit_log(
    ticker: str | None = None,
    store: FinancialFactStore = Depends(get_fact_store),
):
    return {
        "history": store.audit_history(ticker.upper() if ticker else None),
        "human_reviews": [r.model_dump(mode="json") for r in store.list_reviews()],
    }


@router.get("/financial/coverage/{ticker}", response_model=CoverageResponse)
def get_coverage(
    ticker: str,
    store: FinancialFactStore = Depends(get_fact_store),
    idx=Depends(research_index),
):
    t_up = ticker.upper()
    co = get_company(t_up)
    if co is None:
        return CoverageResponse(
            ticker=t_up,
            coverage_level="none",
            missing_gaps=[f"Ticker {t_up} is not registered in the Indian issuer registry."],
        )

    docs = [d for d in idx.documents if d.ticker.upper() == t_up]
    extracted_docs = [
        d for d in docs if d.extraction_status in {"extracted", "partial_ocr_required"}
    ]
    facts = store.query(ticker=t_up, include_quarters=True)
    metrics = sorted({f.normalized_metric for f in facts})
    fys = sorted({f.financial_year for f in facts})
    qtrs = sorted({f"{f.financial_year} {f.fiscal_quarter}" for f in facts if f.fiscal_quarter})
    bases = sorted({f.consolidated_or_standalone for f in facts})
    stds = sorted({f.accounting_standard for f in facts})
    audit_counts: dict[str, int] = {}
    for f in facts:
        audit_counts[f.audit_status] = audit_counts.get(f.audit_status, 0) + 1

    notes: list[str] = []
    gaps: list[str] = []
    if any(s.startswith("SEC_20F") for s in stds):
        notes.append(
            f"Facts for {t_up} are sourced from official SEC Form 20-F filings ({', '.join(stds)}). "
            "Indian IndAS / RBI domestic annual report figures may differ."
        )
    if t_up == "TATAMOTORS_LEGACY":
        notes.append(
            "Pre-demerger historical entity valid through 2025-09-30. Do NOT merge with TMPV or TMCV."
        )
    if t_up in {"TMPV", "TMCV"}:
        notes.append("Post-demerger entity effective 2025-10-01. Predecessor: TATAMOTORS_LEGACY.")
    if t_up == "TCS":
        gaps.append(
            "No documents or financial facts indexed for TCS (not US-listed; automated NSE/IR download blocked)."
        )
    elif len(extracted_docs) < len(docs):
        gaps.append(
            f"{len(docs) - len(extracted_docs)} registered document(s) remain pending/inaccessible."
        )
    if len(facts) == 0:
        level = "none"
    elif len(facts) >= 20 and len(fys) >= 2:
        level = "substantial"
    elif len(facts) >= 8:
        level = "partial"
    else:
        level = "limited"

    is_bank = is_banking_company(t_up, co.sector)
    expected_metrics = [
        k
        for k, d in METRIC_DEFINITIONS.items()
        if (d.banking_only if is_bank else not d.banking_only)
        or (is_bank and d.statement_type in {"income_statement", "balance_sheet"})
    ]
    missing_metrics = sorted(m for m in expected_metrics if m not in metrics)

    applicable_formulas = sorted(
        fid for fid in FORMULA_REGISTRY if check_formula_applicability(fid, is_bank=is_bank)[0]
    )
    not_applicable_formulas = sorted(
        fid for fid in (INDUSTRIAL_ONLY_FORMULAS if is_bank else BANKING_ONLY_FORMULAS)
    )
    req_map = {
        "revenue_growth": {"revenue_from_operations"},
        "pat_growth": {"profit_after_tax"},
        "operating_margin": {"ebit", "revenue_from_operations"},
        "net_profit_margin": {"profit_after_tax", "revenue_from_operations"},
        "debt_to_equity": {"total_equity"},
        "current_ratio": {"current_assets", "current_liabilities"},
        "free_cash_flow": {"operating_cash_flow", "capital_expenditure"},
        "nii_growth": {"net_interest_income"},
        "deposits_growth": {"deposits"},
        "advances_growth": {"advances"},
        "credit_to_deposit_ratio": {"advances", "deposits"},
        "debt_growth": {"long_term_borrowings", "short_term_borrowings"},
        "ebitda_margin": {"ebitda", "revenue_from_operations"},
    }
    supported_formulas = sorted(
        fid for fid in applicable_formulas if req_map.get(fid, set()).issubset(set(metrics))
    )
    unsupported_formulas = sorted(
        fid for fid in applicable_formulas if fid not in supported_formulas
    )

    period_cov: dict[str, dict] = {}
    for fy in fys:
        pf = [f for f in facts if f.financial_year == fy]
        period_cov[fy] = {
            "facts_count": len(pf),
            "bases": sorted({f.consolidated_or_standalone for f in pf}),
            "statements": sorted({f.statement_type for f in pf}),
            "human_verified": sum(1 for f in pf if f.human_verified),
        }

    human_verified_count = sum(1 for f in facts if f.human_verified)
    flagged_count = sum(
        1
        for f in facts
        if f.review_status
        in {"human_rejected", "flagged_ambiguous_unit", "flagged_incorrect_period"}
    )
    quality_score = None
    if len(facts) == 0:
        q_reason = "No financial facts extracted."
    elif missing_metrics:
        q_reason = f"Withheld: {len(missing_metrics)} essential metric(s) missing for {t_up}."
    elif human_verified_count < len(facts):
        q_reason = f"Withheld: only {human_verified_count}/{len(facts)} facts are human-verified."
    else:
        quality_score = 1.0
        q_reason = "All expected metrics extracted and human-verified."

    return CoverageResponse(
        ticker=t_up,
        company_id=co.company_id,
        legal_issuer=co.legal_issuer,
        sector=co.sector,
        is_banking_issuer=is_bank,
        documents_registered=len(docs),
        documents_extracted=len(extracted_docs),
        documents_missing_or_failed=len(docs) - len(extracted_docs),
        facts_extracted=len(facts),
        metrics_available=metrics,
        financial_years_covered=fys,
        quarters_covered=qtrs,
        bases_covered=bases,
        accounting_standards=stds,
        audit_statuses=audit_counts,
        coverage_level=level,  # type: ignore[arg-type]
        overall_quality_score=quality_score,
        quality_score_reason=q_reason,
        missing_metrics=missing_metrics,
        supported_formulas=supported_formulas,
        unsupported_formulas=unsupported_formulas,
        not_applicable_formulas=not_applicable_formulas,
        period_coverage=period_cov,
        human_verified_facts=human_verified_count,
        flagged_facts=flagged_count,
        source_notes=notes,
        missing_gaps=gaps,
        last_extracted_at=max((f.extracted_at for f in facts), default=None),
    )
