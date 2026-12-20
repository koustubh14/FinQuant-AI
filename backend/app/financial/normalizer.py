"""Exact Decimal parsing, unit/scale normalization, and strict comparability validation."""

import re
from decimal import Decimal, InvalidOperation

from app.financial.schemas import ComparabilityCheck, FinancialFact
from app.financial.taxonomy import SCALE_FACTORS
from app.research.registry import get_company

_NUM_RE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")


def parse_decimal_value(raw: str) -> tuple[Decimal | None, int]:
    """Parse Indian/international formatted financial strings into exact Decimal + sign.

    Handles:
    - Parenthetical negatives: ``(1,22,916)`` -> ``(-122916, -1)``
    - Indian lakh/crore grouping: ``10,75,675`` -> ``(1075675, 1)``
    - Currency symbols / percent signs: ``₹ 4,39,695``, ``19.71%``, ``US$ 27,153.7``
    - Nil / dash indicators: ``-``, ``—``, ``N/A`` -> ``(None, 1)``
    """
    cleaned = raw.strip()
    if not cleaned or cleaned in {"-", "—", "–", "NA", "N/A", "nil", "Nil"}:
        return None, 1

    is_negative = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        is_negative = True
        cleaned = cleaned[1:-1].strip()

    # Strip currency markers and trailing percent
    cleaned = (
        cleaned.replace("₹", "")
        .replace("US$", "")
        .replace("Rs.", "")
        .replace("Rs", "")
        .replace("$", "")
        .replace("%", "")
        .strip()
    )

    if cleaned.startswith("-") or cleaned.startswith("−"):
        is_negative = True
        cleaned = cleaned[1:].strip()

    match = _NUM_RE.search(cleaned)
    if not match:
        return None, 1

    digits = match.group(0).replace(",", "")
    try:
        val = Decimal(digits)
    except InvalidOperation:
        return None, 1

    if is_negative and val > 0:
        val = -val
    sign = -1 if val < 0 else 1
    return val, sign


def normalize_unit_scale(unit: str) -> tuple[str, Decimal]:
    """Map unit text to canonical unit label and exact Decimal multiplier."""
    key = unit.strip().lower()
    if key in SCALE_FACTORS:
        canon = (
            key.rstrip("s")
            if key
            in {
                "crores",
                "lakhs",
                "millions",
                "billions",
                "thousands",
                "units",
                "rupees",
                "dollars",
            }
            else key
        )
        return canon, SCALE_FACTORS[key]
    if "crore" in key or key in {"cr", "cr."}:
        return "crore", SCALE_FACTORS["crore"]
    if "lakh" in key or key in {"lac", "lacs"}:
        return "lakh", SCALE_FACTORS["lakh"]
    if "million" in key or key in {"mn", "mm"}:
        return "million", SCALE_FACTORS["million"]
    if "billion" in key or key in {"bn"}:
        return "billion", SCALE_FACTORS["billion"]
    if "thousand" in key or key in {"k"}:
        return "thousand", SCALE_FACTORS["thousand"]
    if "percent" in key or key == "%":
        return "percent", Decimal("1")
    if "ratio" in key or key == "x":
        return "ratio", Decimal("1")
    return key, Decimal("1")


def to_base_currency(value: Decimal, unit: str) -> Decimal:
    """Convert scaled value (e.g. crore or million) into exact base currency units."""
    _, factor = normalize_unit_scale(unit)
    return value * factor


def convert_unit(value: Decimal, from_unit: str, to_unit: str) -> Decimal:
    """Convert exact Decimal between compatible scale units (same currency only)."""
    _, f_from = normalize_unit_scale(from_unit)
    _, f_to = normalize_unit_scale(to_unit)
    if f_to == Decimal("0"):
        raise ValueError(f"Invalid target unit scale: {to_unit}")
    return (value * f_from) / f_to


DOMESTIC_STANDARDS = frozenset({"IndAS", "RBI_Indian_GAAP"})
SEC_20F_STANDARDS = frozenset({"SEC_20F_US_GAAP", "SEC_20F_IFRS"})


def accounting_standard_origin(standard: str) -> str:
    if standard in DOMESTIC_STANDARDS:
        return "domestic_indian_statutory"
    if standard in SEC_20F_STANDARDS:
        return "sec_form_20f"
    if standard in {"US_GAAP", "IFRS"}:
        return "international_gaap_ifrs"
    return "unknown"


def check_comparability(
    current: FinancialFact,
    previous: FinancialFact,
    *,
    allow_corporate_action_lineage: bool = False,
    allow_cross_standard_conversion: bool = False,
) -> ComparabilityCheck:
    """Validate whether two financial facts can be deterministically compared.

    Refuses silent merging across different entities, reporting bases, currencies,
    accounting standards (e.g. IndAS vs US GAAP vs IFRS), domestic Indian filings vs
    SEC Form 20-F, instant/duration semantics, or incompatible period granularities.
    """
    reasons: list[str] = []
    warnings: list[str] = []
    corp_warning: str | None = None

    # 1. Entity identity & corporate action lineage
    if current.company_id != previous.company_id:
        cur_co = get_company(current.ticker)
        prev_co = get_company(previous.ticker)
        is_lineage = bool(
            cur_co
            and prev_co
            and (
                cur_co.predecessor_company_id == prev_co.company_id
                or prev_co.predecessor_company_id == cur_co.company_id
            )
        )
        if is_lineage and allow_corporate_action_lineage:
            corp_warning = (
                f"Corporate-action boundary crossed ({previous.ticker} -> {current.ticker}); "
                "figures reflect different legal perimeters (e.g. demerger) and require adjustment."
            )
            warnings.append(corp_warning)
        else:
            reasons.append(
                f"Entity mismatch: {current.company_id} ({current.ticker}) vs "
                f"{previous.company_id} ({previous.ticker}). "
                + (
                    "These are predecessor/successor entities around a demerger and are NOT directly comparable."
                    if is_lineage
                    else "Cross-company facts cannot be merged."
                )
            )

    # 2. Same normalized metric
    if current.normalized_metric != previous.normalized_metric:
        reasons.append(
            f"Metric mismatch: {current.normalized_metric} vs {previous.normalized_metric}."
        )

    # 3. Consolidated vs standalone basis
    if current.consolidated_or_standalone != previous.consolidated_or_standalone and "both" not in {
        current.consolidated_or_standalone,
        previous.consolidated_or_standalone,
    }:
        reasons.append(
            f"Reporting basis mismatch: {current.consolidated_or_standalone} vs "
            f"{previous.consolidated_or_standalone}."
        )

    # 4. Currency check (never mix INR and USD silently)
    if current.currency != previous.currency:
        reasons.append(
            f"Currency mismatch: {current.currency} vs {previous.currency}. "
            "No automatic FX conversion is performed without explicit period FX rates."
        )

    # 5. Instant vs duration
    if current.instant_or_duration != previous.instant_or_duration:
        reasons.append(
            f"Measurement type mismatch: {current.instant_or_duration} vs "
            f"{previous.instant_or_duration}."
        )

    # 6. Full-year vs quarterly/YTD granularity
    cur_q = current.fiscal_quarter or "FY"
    prev_q = previous.fiscal_quarter or "FY"
    if (cur_q == "FY") != (prev_q == "FY"):
        reasons.append(
            f"Period granularity mismatch: {current.financial_year} {cur_q} vs "
            f"{previous.financial_year} {prev_q}."
        )
    elif cur_q != prev_q and (cur_q in {"H1", "9M"} or prev_q in {"H1", "9M"}):
        reasons.append(f"YTD/cumulative period mismatch: {cur_q} vs {prev_q}.")

    # 7. Accounting standard & statutory-source origin check (strict: NO silent cross-standard mixing)
    if current.accounting_standard != previous.accounting_standard:
        if not allow_cross_standard_conversion:
            reasons.append(
                f"Accounting standard mismatch: {current.accounting_standard} "
                f"({accounting_standard_origin(current.accounting_standard)}) vs "
                f"{previous.accounting_standard} "
                f"({accounting_standard_origin(previous.accounting_standard)}). "
                "Explicit cross-standard reconciliation/conversion rules are required."
            )
        else:
            warnings.append(
                f"Explicit cross-standard conversion enabled: {current.accounting_standard} vs "
                f"{previous.accounting_standard}."
            )

    # 7b. Restated value notice
    if current.restatement_status == "restated" or previous.restatement_status == "restated":
        warnings.append(
            f"Restated disclosure detected ({current.financial_year}: {current.restatement_status}, "
            f"{previous.financial_year}: {previous.restatement_status})."
        )

    # 8. Unit scale difference (allowed because exact Decimal conversion handles it!)
    if current.unit != previous.unit and current.currency == previous.currency:
        warnings.append(f"Scale normalized during comparison: {current.unit} vs {previous.unit}.")

    # 9. Audit status warning
    if (
        current.audit_status == "non_audited_press_release"
        or previous.audit_status == "non_audited_press_release"
    ):
        warnings.append(
            "At least one input comes from a non-audited press release; verify against audited filings."
        )

    # 10. Corporate action perimeter notes (e.g. HDFC merger / RIL demerger / TMPV FY26)
    if current.notes and "demerger" in current.notes.lower():
        warnings.append(current.notes)
    if previous.notes and "demerger" in previous.notes.lower() and previous.notes != current.notes:
        warnings.append(previous.notes)

    return ComparabilityCheck(
        comparable=(len(reasons) == 0),
        reasons=reasons,
        warnings=warnings,
        corporate_action_warning=corp_warning,
    )
