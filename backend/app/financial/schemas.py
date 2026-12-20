"""Typed Pydantic schemas for Phase 2 Financial Intelligence & Deterministic Claim Verification."""

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

StatementType = Literal["income_statement", "balance_sheet", "cash_flow", "banking"]
ReportingBasis = Literal["consolidated", "standalone", "both", "unknown"]
InstantOrDuration = Literal["instant", "duration"]
AccountingStandard = Literal[
    "IndAS",
    "IFRS",
    "US_GAAP",
    "RBI_Indian_GAAP",
    "SEC_20F_US_GAAP",
    "SEC_20F_IFRS",
    "unknown",
]
AuditStatus = Literal[
    "audited", "unaudited", "limited_review", "non_audited_press_release", "unknown"
]
RestatementStatus = Literal["original", "restated", "reclassified", "comparative", "unknown"]
ValidationStatus = Literal["valid", "warning", "invalid", "unverified"]
ReviewStatus = Literal[
    "unreviewed",
    "agent_source_checked",
    "human_confirmed",
    "human_rejected",
    "human_corrected",
    "flagged_ambiguous_unit",
    "flagged_incorrect_period",
]
ReviewAction = Literal[
    "confirm",
    "reject",
    "correct_value",
    "correct_metric",
    "flag_ambiguous_unit",
    "flag_incorrect_period",
]
ClaimVerdict = Literal[
    "SUPPORTED",
    "CONTRADICTED",
    "PARTIALLY_SUPPORTED",
    "INSUFFICIENT_EVIDENCE",
    "NOT_COMPARABLE",
    "INVALID_CLAIM",
]
FormulaApplicability = Literal["applicable", "not_applicable"]


def _serialize_decimal(val: Decimal | None) -> str | None:
    if val is None:
        return None
    # Preserve exact precision without scientific notation where practical
    normalized = format(val, "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    return normalized or "0"


class FinancialFact(BaseModel):
    """Structured, traceable financial disclosure fact preserving exact Decimal values."""

    model_config = ConfigDict(allow_inf_nan=False)

    fact_id: str
    company_id: str
    legal_issuer: str
    ticker: str
    document_id: str
    source_document_type: str
    source_document_url: str | None = None
    source_checksum: str | None = None
    source_page: int | None = None
    source_section: str = "Financial Statements"
    source_chunk_id: str | None = None
    table_title: str | None = None
    original_line_item: str
    normalized_metric: str
    statement_type: StatementType
    raw_value: str
    normalized_value: Decimal
    currency: str  # "INR", "USD", "PERCENT", "RATIO", "INR_PER_SHARE", "USD_PER_SHARE"
    unit: str  # e.g., "crore", "million", "percent", "ratio", "rupee_per_share"
    scale: Decimal = Decimal("1")  # multiplier to base unit (e.g., 1e7 for crore, 1e6 for million)
    sign: Literal[1, -1] = 1
    period_start: str | None = None
    period_end: str | None = None
    instant_or_duration: InstantOrDuration
    financial_year: str  # e.g. "FY2025-26"
    fiscal_quarter: str | None = None  # e.g. "Q1", "Q2", "Q3", "Q4", "H1", "9M", None for full year
    consolidated_or_standalone: ReportingBasis = "unknown"
    accounting_standard: AccountingStandard = "unknown"
    source_format: Literal["pdf", "html", "htm", "ixbrl", "text", "unknown"] = "unknown"
    extraction_method: str
    audit_status: AuditStatus = "unknown"
    restatement_status: RestatementStatus = "original"
    extraction_confidence: float = Field(ge=0.0, le=1.0)
    validation_status: ValidationStatus = "valid"
    version: int = 1
    extracted_at: str
    notes: str | None = None
    review_status: ReviewStatus = "unreviewed"
    human_verified: bool = False
    human_corrected_value: str | None = None
    human_corrected_metric: str | None = None
    last_reviewed_at: str | None = None
    last_reviewer_id: str | None = None

    @field_serializer("normalized_value", "scale")
    def serialize_dec(self, value: Decimal) -> str:
        return _serialize_decimal(value) or "0"


class CitationRef(BaseModel):
    """Verified citation pointing to an indexed research chunk and official document."""

    chunk_id: str | None = None
    document_id: str
    document_title: str | None = None
    ticker: str
    financial_year: str
    page: int | None = None
    section: str | None = None
    source_url: str | None = None
    document_checksum: str | None = None
    verified: bool = False
    excerpt: str | None = None


class ComputedMetric(BaseModel):
    """Deterministic Python Decimal calculation with complete audit lineage."""

    model_config = ConfigDict(allow_inf_nan=False)

    metric_id: str
    company_id: str
    ticker: str
    normalized_metric: str
    display_name: str
    formula_id: str
    formula_version: str
    formula_expression: str
    value: Decimal | None = None
    unit: str  # "percent", "ratio", "INR_base", "INR_crore", "USD_million"
    reporting_period: str
    comparison_period: str | None = None
    consolidated_or_standalone: ReportingBasis
    accounting_standard: AccountingStandard
    currency: str
    input_fact_ids: list[str] = Field(default_factory=list)
    source_document_ids: list[str] = Field(default_factory=list)
    source_chunk_ids: list[str] = Field(default_factory=list)
    calculated_at: str
    validation_status: ValidationStatus
    alternative_definition: str | None = None
    warnings: list[str] = Field(default_factory=list)
    citations: list[CitationRef] = Field(default_factory=list)

    @field_serializer("value")
    def serialize_val(self, value: Decimal | None) -> str | None:
        return _serialize_decimal(value)


class ComparabilityCheck(BaseModel):
    comparable: bool
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    corporate_action_warning: str | None = None


class FinancialCompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ticker: str = Field(min_length=1, max_length=32)
    metric: str = Field(min_length=2, max_length=80)
    current_period: str = Field(min_length=4, max_length=32)
    previous_period: str = Field(min_length=4, max_length=32)
    basis: ReportingBasis = "consolidated"
    allow_corporate_action_lineage: bool = False

    @field_validator("ticker")
    @classmethod
    def norm_ticker(cls, v: str) -> str:
        return v.strip().upper()


class FinancialCompareResponse(BaseModel):
    ticker: str
    metric: str
    current_period: str
    previous_period: str
    basis: ReportingBasis
    comparability: ComparabilityCheck
    current_fact: FinancialFact | None = None
    previous_fact: FinancialFact | None = None
    absolute_change: str | None = None
    percent_change: str | None = None
    unit: str | None = None
    formula: str | None = None
    citations: list[CitationRef] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class FinancialCalculateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ticker: str = Field(min_length=1, max_length=32)
    formula_id: str = Field(min_length=2, max_length=64)
    financial_year: str = Field(min_length=4, max_length=24)
    comparison_year: str | None = Field(default=None, max_length=24)
    basis: ReportingBasis = "consolidated"
    fiscal_quarter: str | None = None

    @field_validator("ticker")
    @classmethod
    def norm_ticker(cls, v: str) -> str:
        return v.strip().upper()


class ClaimVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    claim: str = Field(min_length=5, max_length=600)
    ticker: str | None = Field(default=None, max_length=32)
    financial_year: str | None = Field(default=None, max_length=24)
    comparison_year: str | None = Field(default=None, max_length=24)
    basis: ReportingBasis = "consolidated"
    tolerance_pp: float = Field(default=0.5, ge=0.0, le=10.0)
    tolerance_rel_pct: float = Field(default=1.0, ge=0.0, le=20.0)

    @field_validator("ticker")
    @classmethod
    def norm_ticker(cls, v: str | None) -> str | None:
        return v.strip().upper() if v else None


class ClaimVerifyResponse(BaseModel):
    verdict: ClaimVerdict
    claim: str
    ticker: str | None = None
    company_id: str | None = None
    metric: str | None = None
    reporting_period: str | None = None
    comparison_period: str | None = None
    basis: ReportingBasis = "consolidated"
    claim_direction: str | None = None
    claimed_value: str | None = None
    claimed_unit: str | None = None
    calculated_value: str | None = None
    calculated_unit: str | None = None
    tolerance_applied: str | None = None
    explanation: str
    underlying_facts: list[FinancialFact] = Field(default_factory=list)
    computed_metric: ComputedMetric | None = None
    formula: str | None = None
    input_fact_ids: list[str] = Field(default_factory=list)
    citations: list[CitationRef] = Field(default_factory=list)
    comparability_warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    llm_used: bool = False


class StatementRow(BaseModel):
    normalized_metric: str
    display_name: str
    original_line_item: str
    period_values: dict[str, str]
    period_raw_values: dict[str, str]
    currency: str
    unit: str
    accounting_standard: str
    audit_status: str
    fact_ids: dict[str, str]
    source_pages: dict[str, int | None]


class StatementResponse(BaseModel):
    ticker: str
    company_id: str
    legal_issuer: str
    statement_type: StatementType
    basis: ReportingBasis
    periods: list[str]
    currency: str | None = None
    unit: str | None = None
    accounting_standards: list[str] = Field(default_factory=list)
    rows: list[StatementRow] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    is_banking_issuer: bool = False


class CoverageResponse(BaseModel):
    ticker: str
    company_id: str | None = None
    legal_issuer: str | None = None
    sector: str | None = None
    is_banking_issuer: bool = False
    documents_registered: int = 0
    documents_extracted: int = 0
    documents_missing_or_failed: int = 0
    facts_extracted: int = 0
    metrics_available: list[str] = Field(default_factory=list)
    financial_years_covered: list[str] = Field(default_factory=list)
    quarters_covered: list[str] = Field(default_factory=list)
    bases_covered: list[str] = Field(default_factory=list)
    accounting_standards: list[str] = Field(default_factory=list)
    audit_statuses: dict[str, int] = Field(default_factory=dict)
    coverage_level: Literal["substantial", "partial", "limited", "none"] = "none"
    overall_quality_score: float | None = None  # Intentionally null when essential inputs missing
    quality_score_reason: str | None = None
    missing_metrics: list[str] = Field(default_factory=list)
    supported_formulas: list[str] = Field(default_factory=list)
    unsupported_formulas: list[str] = Field(default_factory=list)
    not_applicable_formulas: list[str] = Field(default_factory=list)
    period_coverage: dict[str, dict[str, Any]] = Field(default_factory=dict)
    human_verified_facts: int = 0
    flagged_facts: int = 0
    source_notes: list[str] = Field(default_factory=list)
    missing_gaps: list[str] = Field(default_factory=list)
    last_extracted_at: str | None = None


class FactReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: ReviewAction
    reviewer_id: str = Field(min_length=2, max_length=64)
    reason: str = Field(min_length=3, max_length=500)
    corrected_raw_value: str | None = Field(default=None, max_length=64)
    corrected_metric: str | None = Field(default=None, max_length=80)
    source_page_checked: int | None = Field(default=None, ge=1)


class FactReviewRecord(BaseModel):
    review_id: str
    fact_id: str
    action: ReviewAction
    resulting_status: ReviewStatus
    reviewer_id: str
    reason: str
    original_raw_value: str
    original_metric: str
    corrected_raw_value: str | None = None
    corrected_metric: str | None = None
    source_page_checked: int | None = None
    reviewed_at: str
