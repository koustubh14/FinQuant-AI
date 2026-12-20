"""Deterministic template-based financial claim verification engine (ZERO LLM)."""

import re
from decimal import Decimal

from app.financial.formulas import (
    compute_growth_rate,
    compute_ratio,
    synthesize_total_borrowings,
)
from app.financial.normalizer import check_comparability, to_base_currency
from app.financial.schemas import (
    CitationRef,
    ClaimVerifyRequest,
    ClaimVerifyResponse,
    ComputedMetric,
    FinancialFact,
)
from app.financial.store import FinancialFactStore
from app.research.registry import get_company

_TICKER_PATTERNS: list[tuple[str, str]] = [
    (r"\bTATAMOTORS[_\s-]?LEGACY\b", "TATAMOTORS_LEGACY"),
    (r"\bTMPV\b|\btata motors passenger vehicles\b", "TMPV"),
    (r"\bTMCV\b|\btata motors commercial\b|\btml commercial\b", "TMCV"),
    (r"\bRELIANCE\b|\bRIL\b|\breliance industries\b", "RELIANCE"),
    (r"\bHDFCBANK\b|\bhdfc bank\b", "HDFCBANK"),
    (r"\bINFY\b|\binfosys\b", "INFY"),
    (r"\bTCS\b|\btata consultancy\b", "TCS"),
    (r"\bTATAMOTORS\b|\btata motors\b", "TATAMOTORS_LEGACY"),
]

_METRIC_PATTERNS: list[tuple[str, str]] = [
    (r"\bnet\s+npa\b|\bnnpa\b", "net_npa"),
    (r"\bgross\s+npa\b|\bgnpa\b|\bgross non-performing\b", "gross_npa"),
    (r"\bnet interest margin\b|\bnim\b", "net_interest_margin"),
    (r"\bnet interest income\b|\bnet interest revenue\b|\bnii\b", "net_interest_income"),
    (r"\bcapital adequacy\b|\bcar\b|\bcrar\b", "capital_adequacy_ratio"),
    (r"\btier\s*(?:1|i)\s*capital\b", "tier1_capital_ratio"),
    (r"\bcasa\b", "casa_ratio"),
    (
        r"\bcredit[- ]to[- ]deposit\b|\bcd ratio\b|\bloan[- ]to[- ]deposit\b",
        "credit_to_deposit_ratio",
    ),
    (r"\bdeposits?\b", "deposits"),
    (r"\badvances\b|\bloans\b", "advances"),
    (r"\boperating cash flow\b|\bcash flow from operating\b|\bcfo\b", "operating_cash_flow"),
    (r"\bfree cash flow\b|\bfcf\b", "free_cash_flow"),
    (r"\bcurrent ratio\b", "current_ratio"),
    (r"\bdebt[- ]to[- ]equity\b|\bd/e\b", "debt_to_equity"),
    (r"\bnet profit margin\b|\bpat margin\b|\bprofit margin\b", "net_profit_margin"),
    (r"\boperating margin\b|\bebit margin\b", "operating_margin"),
    (r"\bprofit after tax\b|\bnet profit\b|\bnet income\b|\bpat\b", "profit_after_tax"),
    (r"\boperating profit\b|\bebit\b", "ebit"),
    (r"\btotal borrowings?\b|\btotal debt\b|\bdebt\b|\bborrowings?\b", "total_borrowings"),
    (r"\btotal assets?\b", "total_assets"),
    (r"\btotal equity\b|\bshareholders'?\s*equity\b", "total_equity"),
    (r"\brevenue(?:s)?(?:\s+from\s+operations)?\b|\bsales\b", "revenue_from_operations"),
]

_FY_RE = re.compile(r"\bFY\s*(\d{4})(?:\s*-\s*(\d{2,4}))?\b", re.IGNORECASE)
_NUM_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_NUM_RATIO_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:x\b|times\b)", re.IGNORECASE)
_NUM_THRESHOLD_RE = re.compile(
    r"\b(?:above|below|under|over|exceeded|greater than|less than|more than)\s+(\d+(?:\.\d+)?)\b(?!\s*%)",
    re.IGNORECASE,
)


def _normalize_fy(raw_fy: str) -> str:
    m = _FY_RE.search(raw_fy)
    if not m:
        return raw_fy.strip().upper()
    y1 = int(m.group(1))
    y2_str = m.group(2)
    if y2_str:
        y2 = y2_str[-2:]
        return f"FY{y1}-{y2}"
    # Single-year shorthand like "FY2026" means Indian FY2025-26
    return f"FY{y1 - 1}-{str(y1)[-2:]}"


def _previous_fy(fy: str) -> str | None:
    m = re.match(r"FY(\d{4})-(\d{2})", fy)
    if not m:
        return None
    y1 = int(m.group(1)) - 1
    y2 = int(m.group(2)) - 1
    return f"FY{y1}-{y2:02d}"


_TOLERANCE_BY_METRIC: dict[str, Decimal] = {
    "revenue_from_operations": Decimal("0.5"),
    "profit_after_tax": Decimal("0.5"),
    "operating_margin": Decimal("0.3"),
    "net_profit_margin": Decimal("0.3"),
    "net_interest_margin": Decimal("0.1"),
    "gross_npa": Decimal("0.1"),
    "net_npa": Decimal("0.1"),
    "capital_adequacy_ratio": Decimal("0.1"),
    "tier1_capital_ratio": Decimal("0.1"),
    "casa_ratio": Decimal("0.2"),
    "debt_to_equity": Decimal("0.05"),
    "current_ratio": Decimal("0.05"),
    "credit_to_deposit_ratio": Decimal("0.2"),
}


def _metric_tolerance(metric: str, default_pp: Decimal) -> Decimal:
    return _TOLERANCE_BY_METRIC.get(metric, default_pp)


def _detect_ticker(claim: str) -> str | None:
    for pattern, ticker in _TICKER_PATTERNS:
        if re.search(pattern, claim, re.IGNORECASE):
            return ticker
    return None


def _detect_metric(claim: str) -> str | None:
    for pattern, metric in _METRIC_PATTERNS:
        if re.search(pattern, claim, re.IGNORECASE):
            return metric
    return None


def _detect_direction(claim: str) -> str | None:
    low = claim.lower()
    if any(w in low for w in ("negative", "loss", "below zero")):
        return "negative"
    if any(w in low for w in ("positive", "above zero")):
        return "positive"
    if any(w in low for w in ("above", "exceeded", "greater than", "over", "more than")):
        return "above"
    if any(w in low for w in ("below", "under", "less than")):
        return "below"
    if any(
        w in low for w in ("increased", "grew", "rose", "improved", "higher", "expanded", "up ")
    ):
        return "increased"
    if any(
        w in low
        for w in (
            "decreased",
            "declined",
            "fell",
            "dropped",
            "lower",
            "contracted",
            "reduced",
            "down ",
        )
    ):
        return "decreased"
    return None


def _citations(
    facts: list[FinancialFact], computed: ComputedMetric | None = None
) -> list[CitationRef]:
    if computed and computed.citations:
        return computed.citations
    refs: list[CitationRef] = []
    seen: set[tuple[str, int | None, str | None]] = set()
    for f in facts:
        k = (f.document_id, f.source_page, f.source_chunk_id)
        if k in seen:
            continue
        seen.add(k)
        refs.append(
            CitationRef(
                chunk_id=f.source_chunk_id,
                document_id=f.document_id,
                ticker=f.ticker,
                financial_year=f.financial_year,
                page=f.source_page,
                section=f.source_section,
                source_url=f.source_document_url,
                document_checksum=f.source_checksum,
                verified=bool(f.source_chunk_id or f.source_document_url),
                excerpt=f"{f.original_line_item}: {f.raw_value} ({f.unit}, {f.currency})",
            )
        )
    return refs


def _find_fact(
    store: FinancialFactStore,
    ticker: str,
    metric: str,
    fy: str,
    basis: str,
) -> FinancialFact | None:
    hits = store.query(
        ticker=ticker,
        metric=metric,
        financial_year=fy,
        basis=basis,
        include_quarters=False,
    )
    if hits:
        return hits[0]
    if metric == "total_borrowings":
        lt = _find_fact(store, ticker, "long_term_borrowings", fy, basis)
        st = _find_fact(store, ticker, "short_term_borrowings", fy, basis)
        return synthesize_total_borrowings(lt, st)
    return None


def verify_claim(request: ClaimVerifyRequest, store: FinancialFactStore) -> ClaimVerifyResponse:
    """Deterministically parse and verify a financial claim against verified facts."""
    claim = request.claim.strip()
    ticker = request.ticker or _detect_ticker(claim)
    metric = _detect_metric(claim)
    direction = _detect_direction(claim)
    pct_match = _NUM_PCT_RE.search(claim)
    ratio_match = _NUM_RATIO_RE.search(claim)
    threshold_match = _NUM_THRESHOLD_RE.search(claim)

    # Guard: invalid / unparseable claim
    if not ticker or not metric:
        missing = []
        if not ticker:
            missing.append("company/ticker")
        if not metric:
            missing.append("financial metric")
        return ClaimVerifyResponse(
            verdict="INVALID_CLAIM",
            claim=claim,
            ticker=ticker,
            metric=metric,
            basis=request.basis,
            explanation=(
                f"Cannot deterministically verify claim: missing recognizable {' and '.join(missing)}. "
                "Specify an issuer (e.g., RELIANCE, HDFCBANK, INFY, TMPV, TMCV) and a supported metric."
            ),
            limitations=[
                "Phase 2 uses deterministic template verification (no LLM free-form parsing)."
            ],
        )

    company = get_company(ticker)
    company_id = company.company_id if company else None

    # Detect financial years
    fy_matches = [_normalize_fy(m.group(0)) for m in _FY_RE.finditer(claim)]
    fy = (
        _normalize_fy(request.financial_year)
        if request.financial_year
        else (fy_matches[0] if fy_matches else "FY2025-26")
    )
    prev_fy = (
        _normalize_fy(request.comparison_year)
        if request.comparison_year
        else (fy_matches[1] if len(fy_matches) >= 2 else _previous_fy(fy))
    )

    # Check if caller explicitly checks cross-entity / non-existent company facts
    all_ticker_facts = store.query(ticker=ticker, include_quarters=False)
    if not all_ticker_facts:
        return ClaimVerifyResponse(
            verdict="INSUFFICIENT_EVIDENCE",
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            comparison_period=prev_fy,
            basis=request.basis,
            explanation=(
                f"No structured annual financial facts are indexed for {ticker}. "
                "Missing evidence is NOT treated as a contradiction."
            ),
            limitations=["Verify document coverage via GET /api/financial/coverage/{ticker}."],
        )

    tol_pp = _metric_tolerance(metric, Decimal(str(request.tolerance_pp)))

    # --- Case A: Derived ratio claims (operating_margin, net_profit_margin, debt_to_equity, current_ratio, credit_to_deposit_ratio) ---
    if metric in {
        "operating_margin",
        "net_profit_margin",
        "debt_to_equity",
        "current_ratio",
        "credit_to_deposit_ratio",
    }:
        num_map = {
            "operating_margin": ("ebit", "revenue_from_operations", True),
            "net_profit_margin": ("profit_after_tax", "revenue_from_operations", True),
            "debt_to_equity": ("total_borrowings", "total_equity", False),
            "current_ratio": ("current_assets", "current_liabilities", False),
            "credit_to_deposit_ratio": ("advances", "deposits", True),
        }
        num_m, den_m, is_pct = num_map[metric]
        num_f = _find_fact(store, ticker, num_m, fy, request.basis)
        den_f = _find_fact(store, ticker, den_m, fy, request.basis)
        if not num_f or not den_f:
            return ClaimVerifyResponse(
                verdict="INSUFFICIENT_EVIDENCE",
                claim=claim,
                ticker=ticker,
                company_id=company_id,
                metric=metric,
                reporting_period=fy,
                comparison_period=prev_fy,
                basis=request.basis,
                explanation=(
                    f"Missing underlying component(s) for {metric} in {fy} ({request.basis}): "
                    f"numerator={num_m} ({'found' if num_f else 'missing'}), "
                    f"denominator={den_m} ({'found' if den_f else 'missing'})."
                ),
            )
        cur_metric = compute_ratio(metric, num_f, den_f, as_percent=is_pct)
        if cur_metric.value is None:
            return ClaimVerifyResponse(
                verdict="NOT_COMPARABLE",
                claim=claim,
                ticker=ticker,
                company_id=company_id,
                metric=metric,
                reporting_period=fy,
                basis=request.basis,
                explanation=" ".join(cur_metric.warnings),
                underlying_facts=[num_f, den_f],
                computed_metric=cur_metric,
                citations=cur_metric.citations,
                comparability_warnings=cur_metric.warnings,
            )

        # Threshold claim (e.g., "Current ratio is above 1.0" or "Debt-to-equity is below 0.5x")
        if ratio_match or threshold_match or (pct_match and direction in {"above", "below"}):
            raw_target = (
                ratio_match.group(1)
                if ratio_match
                else (threshold_match.group(1) if threshold_match else pct_match.group(1))
            )
            target = Decimal(raw_target)
            if direction == "above":
                ok = cur_metric.value > target
            elif direction == "below":
                ok = cur_metric.value < target
            else:
                ok = abs(cur_metric.value - target) <= tol_pp
            return ClaimVerifyResponse(
                verdict="SUPPORTED" if ok else "CONTRADICTED",
                claim=claim,
                ticker=ticker,
                company_id=company_id,
                metric=metric,
                reporting_period=fy,
                basis=request.basis,
                claim_direction=direction,
                claimed_value=str(target),
                claimed_unit="percent" if is_pct else "ratio",
                calculated_value=str(cur_metric.value),
                calculated_unit=cur_metric.unit,
                tolerance_applied=f"±{tol_pp} {'pp' if is_pct else 'x'}",
                explanation=(
                    f"Calculated {metric} for {ticker} ({fy}, {request.basis}) is {cur_metric.value} "
                    f"{cur_metric.unit} vs claimed threshold {direction or '≈'} {target}."
                ),
                underlying_facts=[num_f, den_f],
                computed_metric=cur_metric,
                formula=cur_metric.formula_expression,
                input_fact_ids=cur_metric.input_fact_ids,
                citations=cur_metric.citations,
                comparability_warnings=cur_metric.warnings,
            )

        # Directional comparison across two years (e.g., "Net profit margin improved in FY2025-26")
        if not prev_fy:
            return ClaimVerifyResponse(
                verdict="INSUFFICIENT_EVIDENCE",
                claim=claim,
                ticker=ticker,
                company_id=company_id,
                metric=metric,
                reporting_period=fy,
                basis=request.basis,
                explanation=f"Need a prior period to verify whether {metric} {direction or 'changed'}.",
            )
        pnum_f = _find_fact(store, ticker, num_m, prev_fy, request.basis)
        pden_f = _find_fact(store, ticker, den_m, prev_fy, request.basis)
        if not pnum_f or not pden_f:
            return ClaimVerifyResponse(
                verdict="INSUFFICIENT_EVIDENCE",
                claim=claim,
                ticker=ticker,
                company_id=company_id,
                metric=metric,
                reporting_period=fy,
                comparison_period=prev_fy,
                basis=request.basis,
                explanation=f"Prior-period ({prev_fy}) data unavailable for {metric} on {ticker}.",
            )
        prev_metric = compute_ratio(metric, pnum_f, pden_f, as_percent=is_pct)
        if prev_metric.value is None:
            return ClaimVerifyResponse(
                verdict="NOT_COMPARABLE",
                claim=claim,
                ticker=ticker,
                company_id=company_id,
                metric=metric,
                reporting_period=fy,
                comparison_period=prev_fy,
                basis=request.basis,
                explanation=" ".join(prev_metric.warnings),
            )
        diff = cur_metric.value - prev_metric.value
        if direction == "increased":
            verdict = "SUPPORTED" if diff > 0 else "CONTRADICTED"
        elif direction == "decreased":
            verdict = "SUPPORTED" if diff < 0 else "CONTRADICTED"
        else:
            verdict = "PARTIALLY_SUPPORTED"
        return ClaimVerifyResponse(
            verdict=verdict,  # type: ignore[arg-type]
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            comparison_period=prev_fy,
            basis=request.basis,
            claim_direction=direction,
            calculated_value=f"{cur_metric.value} (vs {prev_metric.value} in {prev_fy}, Δ={diff:+})",
            calculated_unit=cur_metric.unit,
            explanation=(
                f"{ticker} {metric} moved from {prev_metric.value} ({prev_fy}) to {cur_metric.value} ({fy}), "
                f"a change of {diff:+} {cur_metric.unit}."
            ),
            underlying_facts=[num_f, den_f, pnum_f, pden_f],
            computed_metric=cur_metric,
            formula=cur_metric.formula_expression,
            input_fact_ids=cur_metric.input_fact_ids + prev_metric.input_fact_ids,
            citations=cur_metric.citations + prev_metric.citations,
            comparability_warnings=cur_metric.warnings + prev_metric.warnings,
        )

    # --- Case B: Direct reported fact (incl. negative/positive & percent threshold like Gross NPA) ---
    cur_fact = _find_fact(store, ticker, metric, fy, request.basis)
    if not cur_fact:
        # Check if basis mismatch exists
        other_basis = "standalone" if request.basis == "consolidated" else "consolidated"
        alt_fact = _find_fact(store, ticker, metric, fy, other_basis)
        if alt_fact:
            return ClaimVerifyResponse(
                verdict="NOT_COMPARABLE",
                claim=claim,
                ticker=ticker,
                company_id=company_id,
                metric=metric,
                reporting_period=fy,
                comparison_period=prev_fy,
                basis=request.basis,
                explanation=(
                    f"No {request.basis} fact found for {ticker} {metric} in {fy}, but a {other_basis} "
                    f"fact exists ({alt_fact.raw_value} {alt_fact.unit}). Refusing to mix reporting bases."
                ),
                citations=_citations([alt_fact]),
                comparability_warnings=[
                    f"Requested {request.basis}, only {other_basis} available."
                ],
            )
        return ClaimVerifyResponse(
            verdict="INSUFFICIENT_EVIDENCE",
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            comparison_period=prev_fy,
            basis=request.basis,
            explanation=(
                f"No verified {request.basis} disclosure extracted for {ticker} {metric} in {fy}. "
                "Absence of extracted evidence is NOT a contradiction."
            ),
        )

    # Sign claim ("Operating cash flow was negative")
    if direction in {"negative", "positive"}:
        val = cur_fact.normalized_value
        ok = (val < 0) if direction == "negative" else (val > 0)
        return ClaimVerifyResponse(
            verdict="SUPPORTED" if ok else "CONTRADICTED",
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            basis=request.basis,
            claim_direction=direction,
            calculated_value=str(val),
            calculated_unit=f"{cur_fact.currency} ({cur_fact.unit})",
            explanation=(
                f"{ticker} {metric} in {fy} ({request.basis}) was {cur_fact.raw_value} "
                f"({cur_fact.unit}, {cur_fact.currency}), which is {'negative' if val < 0 else 'positive' if val > 0 else 'zero'}."
            ),
            underlying_facts=[cur_fact],
            input_fact_ids=[cur_fact.fact_id],
            citations=_citations([cur_fact]),
        )

    # Threshold claim on percentage metric (e.g. "Gross NPA was below 1.5%")
    if cur_fact.unit == "percent" and pct_match and direction in {"above", "below"}:
        target = Decimal(pct_match.group(1))
        val = cur_fact.normalized_value
        ok = (val > target) if direction == "above" else (val < target)
        return ClaimVerifyResponse(
            verdict="SUPPORTED" if ok else "CONTRADICTED",
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            basis=request.basis,
            claim_direction=direction,
            claimed_value=str(target),
            claimed_unit="percent",
            calculated_value=str(val),
            calculated_unit="percent",
            explanation=(
                f"{ticker} {metric} in {fy} ({request.basis}) was {val}% vs claimed {direction} {target}%."
            ),
            underlying_facts=[cur_fact],
            input_fact_ids=[cur_fact.fact_id],
            citations=_citations([cur_fact]),
        )

    # --- Case C: Two-period growth / directional change claim ---
    if not prev_fy:
        return ClaimVerifyResponse(
            verdict="INSUFFICIENT_EVIDENCE",
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            basis=request.basis,
            explanation=f"A comparison period is required to verify growth/change for {ticker} {metric}.",
            underlying_facts=[cur_fact],
            citations=_citations([cur_fact]),
        )

    prev_fact = _find_fact(store, ticker, metric, prev_fy, request.basis)
    if not prev_fact:
        return ClaimVerifyResponse(
            verdict="INSUFFICIENT_EVIDENCE",
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            comparison_period=prev_fy,
            basis=request.basis,
            explanation=(
                f"Found {fy} {metric} ({cur_fact.raw_value} {cur_fact.unit}) for {ticker}, "
                f"but no comparable {prev_fy} disclosure is indexed."
            ),
            underlying_facts=[cur_fact],
            input_fact_ids=[cur_fact.fact_id],
            citations=_citations([cur_fact]),
        )

    cmp = check_comparability(cur_fact, prev_fact)
    if not cmp.comparable:
        return ClaimVerifyResponse(
            verdict="NOT_COMPARABLE",
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            comparison_period=prev_fy,
            basis=request.basis,
            explanation="Cannot verify claim: " + " ".join(cmp.reasons),
            underlying_facts=[cur_fact, prev_fact],
            citations=_citations([cur_fact, prev_fact]),
            comparability_warnings=cmp.reasons + cmp.warnings,
        )

    # Percentage-point change for % metrics (NIM, Gross NPA, CAR)
    if cur_fact.unit == "percent":
        diff_pp = cur_fact.normalized_value - prev_fact.normalized_value
        if direction == "increased":
            verdict = "SUPPORTED" if diff_pp > 0 else "CONTRADICTED"
        elif direction == "decreased":
            verdict = "SUPPORTED" if diff_pp < 0 else "CONTRADICTED"
        else:
            verdict = "PARTIALLY_SUPPORTED"
        return ClaimVerifyResponse(
            verdict=verdict,  # type: ignore[arg-type]
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            comparison_period=prev_fy,
            basis=request.basis,
            claim_direction=direction,
            calculated_value=f"{diff_pp:+} pp ({prev_fact.normalized_value}% -> {cur_fact.normalized_value}%)",
            calculated_unit="percentage_points",
            explanation=(
                f"{ticker} {metric} moved from {prev_fact.normalized_value}% ({prev_fy}) to "
                f"{cur_fact.normalized_value}% ({fy}), a change of {diff_pp:+} percentage points."
            ),
            underlying_facts=[cur_fact, prev_fact],
            input_fact_ids=[cur_fact.fact_id, prev_fact.fact_id],
            citations=_citations([cur_fact, prev_fact]),
            comparability_warnings=cmp.warnings,
        )

    # Monetary growth claim
    formula_map = {
        "revenue_from_operations": "revenue_growth",
        "profit_after_tax": "pat_growth",
        "net_interest_income": "nii_growth",
        "deposits": "deposits_growth",
        "advances": "advances_growth",
        "total_borrowings": "debt_growth",
    }
    fid = formula_map.get(metric, "revenue_growth")
    computed = compute_growth_rate(fid, cur_fact, prev_fact)
    if computed.value is None:
        return ClaimVerifyResponse(
            verdict="NOT_COMPARABLE",
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            comparison_period=prev_fy,
            basis=request.basis,
            explanation=" ".join(computed.warnings),
            underlying_facts=[cur_fact, prev_fact],
            computed_metric=computed,
            citations=computed.citations,
            comparability_warnings=computed.warnings,
        )

    cur_base = to_base_currency(cur_fact.normalized_value, cur_fact.unit)
    prev_base = to_base_currency(prev_fact.normalized_value, prev_fact.unit)
    actual_pct = computed.value

    if pct_match:
        claimed_pct = Decimal(pct_match.group(1))
        if direction == "decreased":
            claimed_pct = -claimed_pct
        diff = abs(actual_pct - claimed_pct)
        if diff <= tol_pp:
            verdict = "SUPPORTED"
        elif (actual_pct > 0 and claimed_pct > 0) or (actual_pct < 0 and claimed_pct < 0):
            verdict = "PARTIALLY_SUPPORTED"
        else:
            verdict = "CONTRADICTED"
        return ClaimVerifyResponse(
            verdict=verdict,  # type: ignore[arg-type]
            claim=claim,
            ticker=ticker,
            company_id=company_id,
            metric=metric,
            reporting_period=fy,
            comparison_period=prev_fy,
            basis=request.basis,
            claim_direction=direction,
            claimed_value=str(claimed_pct),
            claimed_unit="percent",
            calculated_value=str(actual_pct),
            calculated_unit="percent",
            tolerance_applied=f"±{tol_pp} pp",
            explanation=(
                f"{ticker} {metric} ({request.basis}) changed from {prev_fact.raw_value} ({prev_fy}) to "
                f"{cur_fact.raw_value} ({fy}) {cur_fact.unit} {cur_fact.currency} = {actual_pct:+}% "
                f"vs claimed {claimed_pct:+}% (difference: {diff:.2f} pp, tolerance: ±{tol_pp} pp)."
            ),
            underlying_facts=[cur_fact, prev_fact],
            computed_metric=computed,
            formula=computed.formula_expression,
            input_fact_ids=computed.input_fact_ids,
            citations=computed.citations,
            comparability_warnings=computed.warnings,
        )

    # Pure directional claim ("Debt increased during FY2025-26")
    if direction == "increased":
        verdict = "SUPPORTED" if cur_base > prev_base else "CONTRADICTED"
    elif direction == "decreased":
        verdict = "SUPPORTED" if cur_base < prev_base else "CONTRADICTED"
    else:
        verdict = "PARTIALLY_SUPPORTED"

    return ClaimVerifyResponse(
        verdict=verdict,  # type: ignore[arg-type]
        claim=claim,
        ticker=ticker,
        company_id=company_id,
        metric=metric,
        reporting_period=fy,
        comparison_period=prev_fy,
        basis=request.basis,
        claim_direction=direction,
        calculated_value=f"{actual_pct:+}%",
        calculated_unit="percent",
        explanation=(
            f"{ticker} {metric} ({request.basis}) changed from {prev_fact.raw_value} ({prev_fy}) to "
            f"{cur_fact.raw_value} ({fy}) {cur_fact.unit} {cur_fact.currency} ({actual_pct:+}%)."
        ),
        underlying_facts=[cur_fact, prev_fact],
        computed_metric=computed,
        formula=computed.formula_expression,
        input_fact_ids=computed.input_fact_ids,
        citations=computed.citations,
        comparability_warnings=computed.warnings,
    )
