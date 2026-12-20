"""Deterministic Decimal financial computation engine with complete formula lineage."""

import hashlib
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from app.financial.normalizer import check_comparability, to_base_currency
from app.financial.schemas import CitationRef, ComputedMetric, FinancialFact

FORMULA_VERSION = "1.0.0"

# Separate registries: banking and industrial metrics are NEVER conflated.
BANKING_ONLY_FORMULAS = frozenset(
    {
        "nii_growth",
        "deposits_growth",
        "advances_growth",
        "credit_to_deposit_ratio",
        "nim",
        "gross_npa_ratio",
        "net_npa_ratio",
        "casa_ratio",
        "car_ratio",
        "tier1_ratio",
    }
)
INDUSTRIAL_ONLY_FORMULAS = frozenset(
    {
        "debt_to_equity",
        "current_ratio",
        "free_cash_flow",
        "debt_growth",
        "operating_margin",
        "ebitda_margin",
    }
)

FORMULA_REGISTRY: dict[str, dict[str, str]] = {
    "revenue_growth": {
        "display_name": "Revenue Growth (%)",
        "expression": "((Current Revenue / Previous Revenue) - 1) × 100",
        "unit": "percent",
        "alternative": "Constant-currency revenue growth may differ for IT exporters (e.g. INFY).",
    },
    "pat_growth": {
        "display_name": "PAT / Net Profit Growth (%)",
        "expression": "((Current PAT / Previous PAT) - 1) × 100",
        "unit": "percent",
        "alternative": "Profit attributable to owners vs total profit including NCI can differ.",
    },
    "operating_margin": {
        "display_name": "Operating Margin (%)",
        "expression": "(Operating Profit (EBIT) / Revenue from Operations) × 100",
        "unit": "percent",
        "alternative": "EBITDA margin excludes depreciation & amortization.",
    },
    "net_profit_margin": {
        "display_name": "Net Profit Margin (%)",
        "expression": "(PAT / Revenue from Operations) × 100",
        "unit": "percent",
        "alternative": "Using Total Income instead of Revenue from Operations lowers the ratio.",
    },
    "debt_to_equity": {
        "display_name": "Debt-to-Equity Ratio (x)",
        "expression": "Total Borrowings / Total Equity",
        "unit": "ratio",
        "alternative": "Excludes lease liabilities unless explicitly included as adjusted debt.",
    },
    "current_ratio": {
        "display_name": "Current Ratio (x)",
        "expression": "Total Current Assets / Total Current Liabilities",
        "unit": "ratio",
        "alternative": "Quick ratio additionally excludes inventories.",
    },
    "free_cash_flow": {
        "display_name": "Free Cash Flow",
        "expression": "Operating Cash Flow - |Capital Expenditure|",
        "unit": "same_as_input",
        "alternative": "Does not deduct lease principal repayments or deferred spectrum liabilities.",
    },
    "nii_growth": {
        "display_name": "Net Interest Income Growth (%)",
        "expression": "((Current NII / Previous NII) - 1) × 100",
        "unit": "percent",
        "alternative": "Banking-specific metric; applies to lending institutions (e.g. HDFCBANK).",
    },
    "deposits_growth": {
        "display_name": "Total Deposits Growth (%)",
        "expression": "((Current Deposits / Previous Deposits) - 1) × 100",
        "unit": "percent",
        "alternative": "Banking-specific balance sheet growth metric.",
    },
    "advances_growth": {
        "display_name": "Net Loans / Advances Growth (%)",
        "expression": "((Current Advances / Previous Advances) - 1) × 100",
        "unit": "percent",
        "alternative": "Banking-specific; net of allowance for credit losses (SEC 20-F basis for HDFCBANK).",
    },
    "debt_growth": {
        "display_name": "Total Borrowings Growth (%)",
        "expression": "((Current Total Borrowings / Previous Total Borrowings) - 1) × 100",
        "unit": "percent",
        "alternative": "Computed from total borrowings or (long-term + short-term borrowings).",
    },
    "ebitda_margin": {
        "display_name": "EBITDA Margin (%)",
        "expression": "(EBITDA / Revenue from Operations) × 100",
        "unit": "percent",
        "alternative": "Where EBITDA is not separately reported, derived as EBIT + D&A.",
    },
    "credit_to_deposit_ratio": {
        "display_name": "Credit-to-Deposit Ratio (%)",
        "expression": "(Net Loans & Advances / Total Deposits) × 100",
        "unit": "percent",
        "alternative": "Banking-only metric. Net advances (post credit-loss allowance) used per SEC 20-F disclosure.",
    },
}


def check_formula_applicability(formula_id: str, *, is_bank: bool) -> tuple[bool, str | None]:
    """Explicitly classify unsuitable banking/industrial formulas as NOT_APPLICABLE."""
    if is_bank and formula_id in INDUSTRIAL_ONLY_FORMULAS:
        return (
            False,
            f"NOT_APPLICABLE: '{formula_id}' is an industrial metric and is misleading for banking issuers.",
        )
    if not is_bank and formula_id in BANKING_ONLY_FORMULAS:
        return (
            False,
            f"NOT_APPLICABLE: '{formula_id}' is a banking-specific metric and does not apply to non-bank issuers.",
        )
    return True, None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _round(val: Decimal, places: str = "0.01") -> Decimal:
    return val.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _metric_id(formula_id: str, ticker: str, period: str, input_ids: list[str]) -> str:
    raw = f"{formula_id}|{FORMULA_VERSION}|{ticker}|{period}|{'|'.join(sorted(input_ids))}"
    return f"MET-{formula_id.upper()}-{hashlib.sha256(raw.encode()).hexdigest()[:10]}"


def _citations_from_facts(facts: list[FinancialFact]) -> list[CitationRef]:
    seen: set[tuple[str, int | None, str | None]] = set()
    refs: list[CitationRef] = []
    for f in facts:
        key = (f.document_id, f.source_page, f.source_chunk_id)
        if key in seen:
            continue
        seen.add(key)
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


def _make_invalid(
    formula_id: str,
    ticker: str,
    company_id: str,
    period: str,
    comparison_period: str | None,
    basis: str,
    standard: str,
    currency: str,
    facts: list[FinancialFact],
    warning: str,
    status: str = "warning",
) -> ComputedMetric:
    spec = FORMULA_REGISTRY[formula_id]
    return ComputedMetric(
        metric_id=_metric_id(formula_id, ticker, period, [f.fact_id for f in facts]),
        company_id=company_id,
        ticker=ticker,
        normalized_metric=formula_id,
        display_name=spec["display_name"],
        formula_id=formula_id,
        formula_version=FORMULA_VERSION,
        formula_expression=spec["expression"],
        value=None,
        unit=spec["unit"],
        reporting_period=period,
        comparison_period=comparison_period,
        consolidated_or_standalone=basis,  # type: ignore[arg-type]
        accounting_standard=standard,  # type: ignore[arg-type]
        currency=currency,
        input_fact_ids=[f.fact_id for f in facts],
        source_document_ids=sorted({f.document_id for f in facts}),
        source_chunk_ids=sorted({f.source_chunk_id for f in facts if f.source_chunk_id}),
        calculated_at=_now(),
        validation_status=status,  # type: ignore[arg-type]
        alternative_definition=spec["alternative"],
        warnings=[warning],
        citations=_citations_from_facts(facts),
    )


def compute_growth_rate(
    formula_id: str,
    current: FinancialFact,
    previous: FinancialFact,
    *,
    allow_corporate_action_lineage: bool = False,
) -> ComputedMetric:
    """Compute exact percentage growth rate with strict comparability & zero/negative guards."""
    spec = FORMULA_REGISTRY[formula_id]
    cmp = check_comparability(
        current, previous, allow_corporate_action_lineage=allow_corporate_action_lineage
    )
    period = f"{current.financial_year}" + (
        f" {current.fiscal_quarter}" if current.fiscal_quarter else ""
    )
    prev_period = f"{previous.financial_year}" + (
        f" {previous.fiscal_quarter}" if previous.fiscal_quarter else ""
    )

    if not cmp.comparable:
        return _make_invalid(
            formula_id,
            current.ticker,
            current.company_id,
            period,
            prev_period,
            current.consolidated_or_standalone,
            current.accounting_standard,
            current.currency,
            [current, previous],
            "Not comparable: " + " ".join(cmp.reasons),
            status="invalid",
        )

    cur_base = to_base_currency(current.normalized_value, current.unit)
    prev_base = to_base_currency(previous.normalized_value, previous.unit)

    if prev_base == Decimal("0"):
        return _make_invalid(
            formula_id,
            current.ticker,
            current.company_id,
            period,
            prev_period,
            current.consolidated_or_standalone,
            current.accounting_standard,
            current.currency,
            [current, previous],
            "Growth rate undefined: prior-period denominator is zero.",
            status="invalid",
        )

    warnings = list(cmp.warnings)
    if prev_base < Decimal("0"):
        warnings.append(
            "Prior-period denominator is negative; standard percentage growth is economically distorted "
            "and must be interpreted as absolute change / turnaround rather than headline %."
        )
        return _make_invalid(
            formula_id,
            current.ticker,
            current.company_id,
            period,
            prev_period,
            current.consolidated_or_standalone,
            current.accounting_standard,
            current.currency,
            [current, previous],
            warnings[-1],
            status="warning",
        )

    pct = ((cur_base / prev_base) - Decimal("1")) * Decimal("100")
    return ComputedMetric(
        metric_id=_metric_id(
            formula_id, current.ticker, period, [current.fact_id, previous.fact_id]
        ),
        company_id=current.company_id,
        ticker=current.ticker,
        normalized_metric=formula_id,
        display_name=spec["display_name"],
        formula_id=formula_id,
        formula_version=FORMULA_VERSION,
        formula_expression=spec["expression"],
        value=_round(pct, "0.01"),
        unit="percent",
        reporting_period=period,
        comparison_period=prev_period,
        consolidated_or_standalone=current.consolidated_or_standalone,
        accounting_standard=current.accounting_standard,
        currency="PERCENT",
        input_fact_ids=[current.fact_id, previous.fact_id],
        source_document_ids=sorted({current.document_id, previous.document_id}),
        source_chunk_ids=sorted(
            {f.source_chunk_id for f in (current, previous) if f.source_chunk_id}
        ),
        calculated_at=_now(),
        validation_status="warning" if warnings else "valid",
        alternative_definition=spec["alternative"],
        warnings=warnings,
        citations=_citations_from_facts([current, previous]),
    )


def compute_ratio(
    formula_id: str,
    numerator: FinancialFact,
    denominator: FinancialFact,
    *,
    as_percent: bool = False,
) -> ComputedMetric:
    """Compute exact ratio or margin with entity/basis/currency/denominator checks."""
    spec = FORMULA_REGISTRY[formula_id]
    period = f"{numerator.financial_year}" + (
        f" {numerator.fiscal_quarter}" if numerator.fiscal_quarter else ""
    )
    reasons: list[str] = []
    warnings: list[str] = []

    if numerator.company_id != denominator.company_id:
        reasons.append(f"Entity mismatch: {numerator.company_id} vs {denominator.company_id}.")
    if (
        numerator.financial_year != denominator.financial_year
        or numerator.fiscal_quarter != denominator.fiscal_quarter
    ):
        reasons.append(
            f"Period mismatch: {numerator.financial_year}/{numerator.fiscal_quarter} vs "
            f"{denominator.financial_year}/{denominator.fiscal_quarter}."
        )
    if (
        numerator.consolidated_or_standalone != denominator.consolidated_or_standalone
        and "both"
        not in {numerator.consolidated_or_standalone, denominator.consolidated_or_standalone}
    ):
        reasons.append(
            f"Basis mismatch: {numerator.consolidated_or_standalone} vs {denominator.consolidated_or_standalone}."
        )
    if numerator.currency != denominator.currency:
        reasons.append(f"Currency mismatch: {numerator.currency} vs {denominator.currency}.")
    if reasons:
        return _make_invalid(
            formula_id,
            numerator.ticker,
            numerator.company_id,
            period,
            None,
            numerator.consolidated_or_standalone,
            numerator.accounting_standard,
            "PERCENT" if as_percent else "RATIO",
            [numerator, denominator],
            "Cannot compute ratio: " + " ".join(reasons),
            status="invalid",
        )

    num_base = to_base_currency(numerator.normalized_value, numerator.unit)
    den_base = to_base_currency(denominator.normalized_value, denominator.unit)
    if den_base == Decimal("0"):
        return _make_invalid(
            formula_id,
            numerator.ticker,
            numerator.company_id,
            period,
            None,
            numerator.consolidated_or_standalone,
            numerator.accounting_standard,
            "PERCENT" if as_percent else "RATIO",
            [numerator, denominator],
            "Ratio undefined: denominator is zero.",
            status="invalid",
        )
    if den_base < Decimal("0"):
        warnings.append(
            "Denominator is negative; interpret ratio carefully (e.g. negative equity)."
        )

    val = (num_base / den_base) * (Decimal("100") if as_percent else Decimal("1"))
    return ComputedMetric(
        metric_id=_metric_id(
            formula_id, numerator.ticker, period, [numerator.fact_id, denominator.fact_id]
        ),
        company_id=numerator.company_id,
        ticker=numerator.ticker,
        normalized_metric=formula_id,
        display_name=spec["display_name"],
        formula_id=formula_id,
        formula_version=FORMULA_VERSION,
        formula_expression=spec["expression"],
        value=_round(val, "0.01"),
        unit="percent" if as_percent else "ratio",
        reporting_period=period,
        comparison_period=None,
        consolidated_or_standalone=numerator.consolidated_or_standalone,
        accounting_standard=numerator.accounting_standard,
        currency="PERCENT" if as_percent else "RATIO",
        input_fact_ids=[numerator.fact_id, denominator.fact_id],
        source_document_ids=sorted({numerator.document_id, denominator.document_id}),
        source_chunk_ids=sorted(
            {f.source_chunk_id for f in (numerator, denominator) if f.source_chunk_id}
        ),
        calculated_at=_now(),
        validation_status="warning" if warnings else "valid",
        alternative_definition=spec["alternative"],
        warnings=warnings,
        citations=_citations_from_facts([numerator, denominator]),
    )


def compute_free_cash_flow(
    cfo: FinancialFact,
    capex: FinancialFact,
) -> ComputedMetric:
    """Compute FCF = CFO - |CapEx| in the input reporting unit with explicit sign disclosure."""
    spec = FORMULA_REGISTRY["free_cash_flow"]
    period = f"{cfo.financial_year}" + (f" {cfo.fiscal_quarter}" if cfo.fiscal_quarter else "")
    if (
        cfo.company_id != capex.company_id
        or cfo.financial_year != capex.financial_year
        or cfo.currency != capex.currency
        or cfo.consolidated_or_standalone != capex.consolidated_or_standalone
    ):
        return _make_invalid(
            "free_cash_flow",
            cfo.ticker,
            cfo.company_id,
            period,
            None,
            cfo.consolidated_or_standalone,
            cfo.accounting_standard,
            cfo.currency,
            [cfo, capex],
            "Cannot compute FCF: entity, period, currency, or reporting basis mismatch.",
            status="invalid",
        )

    cfo_base = to_base_currency(cfo.normalized_value, cfo.unit)
    capex_base = abs(to_base_currency(capex.normalized_value, capex.unit))
    fcf_in_cfo_unit = (cfo_base - capex_base) / cfo.scale
    warnings: list[str] = []
    if capex.normalized_value < Decimal("0"):
        warnings.append(
            "CapEx was reported as a cash outflow (negative); subtracted its absolute magnitude from CFO."
        )
    return ComputedMetric(
        metric_id=_metric_id("free_cash_flow", cfo.ticker, period, [cfo.fact_id, capex.fact_id]),
        company_id=cfo.company_id,
        ticker=cfo.ticker,
        normalized_metric="free_cash_flow",
        display_name=spec["display_name"],
        formula_id="free_cash_flow",
        formula_version=FORMULA_VERSION,
        formula_expression=spec["expression"],
        value=_round(fcf_in_cfo_unit, "0.01"),
        unit=cfo.unit,
        reporting_period=period,
        comparison_period=None,
        consolidated_or_standalone=cfo.consolidated_or_standalone,
        accounting_standard=cfo.accounting_standard,
        currency=cfo.currency,
        input_fact_ids=[cfo.fact_id, capex.fact_id],
        source_document_ids=sorted({cfo.document_id, capex.document_id}),
        source_chunk_ids=sorted({f.source_chunk_id for f in (cfo, capex) if f.source_chunk_id}),
        calculated_at=_now(),
        validation_status="warning" if warnings else "valid",
        alternative_definition=spec["alternative"],
        warnings=warnings,
        citations=_citations_from_facts([cfo, capex]),
    )


def synthesize_total_borrowings(
    lt_debt: FinancialFact | None,
    st_debt: FinancialFact | None,
) -> FinancialFact | None:
    """Derive total borrowings = non-current + current borrowings when not explicitly reported."""
    if lt_debt is None or st_debt is None:
        return None
    if (
        lt_debt.company_id != st_debt.company_id
        or lt_debt.financial_year != st_debt.financial_year
        or lt_debt.consolidated_or_standalone != st_debt.consolidated_or_standalone
        or lt_debt.currency != st_debt.currency
    ):
        return None
    total_base = to_base_currency(lt_debt.normalized_value, lt_debt.unit) + to_base_currency(
        st_debt.normalized_value, st_debt.unit
    )
    total_val = total_base / lt_debt.scale
    return FinancialFact(
        fact_id=f"DERIVED-DEBT-{lt_debt.ticker}-{lt_debt.financial_year}-{lt_debt.consolidated_or_standalone[:4]}",
        company_id=lt_debt.company_id,
        legal_issuer=lt_debt.legal_issuer,
        ticker=lt_debt.ticker,
        document_id=lt_debt.document_id,
        source_document_type=lt_debt.source_document_type,
        source_document_url=lt_debt.source_document_url,
        source_checksum=lt_debt.source_checksum,
        source_page=lt_debt.source_page,
        source_section=lt_debt.source_section,
        source_chunk_id=lt_debt.source_chunk_id,
        table_title=lt_debt.table_title,
        original_line_item=f"{lt_debt.original_line_item} + {st_debt.original_line_item}",
        normalized_metric="total_borrowings",
        statement_type="balance_sheet",
        raw_value=f"{lt_debt.raw_value} + {st_debt.raw_value}",
        normalized_value=_round(total_val, "0.01"),
        currency=lt_debt.currency,
        unit=lt_debt.unit,
        scale=lt_debt.scale,
        sign=1 if total_val >= 0 else -1,
        period_start=lt_debt.period_start,
        period_end=lt_debt.period_end,
        instant_or_duration="instant",
        financial_year=lt_debt.financial_year,
        fiscal_quarter=lt_debt.fiscal_quarter,
        consolidated_or_standalone=lt_debt.consolidated_or_standalone,
        accounting_standard=lt_debt.accounting_standard,
        source_format=lt_debt.source_format,
        extraction_method="deterministic-sum-lt-st-borrowings-v1",
        audit_status=lt_debt.audit_status,
        restatement_status=lt_debt.restatement_status,
        extraction_confidence=min(lt_debt.extraction_confidence, st_debt.extraction_confidence),
        validation_status="valid",
        extracted_at=_now(),
        notes=f"Derived deterministically from {lt_debt.fact_id} + {st_debt.fact_id}.",
    )
