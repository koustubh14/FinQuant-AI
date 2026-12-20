"""Unified Phase 5/5.1 ResearchContext, NumericClaim tagging, dashboard summary, and report schemas."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CapabilityState = Literal[
    "AVAILABLE",
    "PARTIALLY_AVAILABLE",
    "MISSING_DATA",
    "INACCESSIBLE",
    "STALE",
    "NOT_APPLICABLE",
]

NumericClaimTag = Literal[
    "SOURCE_FACT",
    "NORMALIZED_FACT",
    "CALCULATED_METRIC",
    "MODEL_ESTIMATE",
    "USER_ASSUMPTION",
    "HYPOTHETICAL_SCENARIO",
]

ReproducibilityStatus = Literal[
    "SNAPSHOT_VERIFIED",
    "PARTIALLY_REPRODUCIBLE",
    "UNAVAILABLE",
]


class NumericClaim(BaseModel):
    """Typed provenance tag attached to every numeric statement in a deterministic report."""

    claim_id: str
    tag: NumericClaimTag
    label: str
    value: str
    unit: str
    currency: str | None = None
    reporting_period: str | None = None
    legal_issuer: str
    basis: str | None = None
    accounting_standard: str | None = None
    source_document_id: str | None = None
    source_page: int | None = None
    source_chunk_id: str | None = None
    formula_id: str | None = None
    notes: str | None = None


class ResearchContext(BaseModel):
    """Common immutable context contract shared across Phases 1–5.1."""

    research_id: str
    company_id: str
    legal_issuer: str
    ticker: str
    exchange: str
    isin: str | None = None
    research_as_of_date: str
    data_retrieved_at: str
    reporting_period: str
    selected_document_ids: list[str] = Field(default_factory=list)
    source_manifest_version: str
    financial_fact_snapshot_version: str
    financial_fact_content_sha256: str | None = None
    forecast_run_ids: list[str] = Field(default_factory=list)
    risk_analysis_ids: list[str] = Field(default_factory=list)
    formula_versions: dict[str, str] = Field(default_factory=dict)
    report_template_version: str = "unified-dossier-v2"
    upstream_snapshot_status: dict[str, str] = Field(default_factory=dict)
    configuration_version: str = "phase5.1-1.1.0"


class CapabilityStatus(BaseModel):
    module: str
    state: CapabilityState
    summary: str
    coverage_detail: dict[str, Any] = Field(default_factory=dict)


class CompanyOverviewResponse(BaseModel):
    context: ResearchContext
    sector: str
    industry: str
    bse_code: str | None = None
    is_active: bool
    predecessor_company_id: str | None = None
    valid_from: str | None = None
    valid_until: str | None = None
    corporate_events: list[dict[str, Any]] = Field(default_factory=list)
    identity_note: str | None = None
    available_filings_count: int
    total_manifest_filings: int
    latest_reporting_period: str | None = None
    last_successful_ingestion: str | None = None
    capabilities: list[CapabilityStatus]
    missing_data_notices: list[str] = Field(default_factory=list)
    llm_used: bool = False


class CoverageIndicators(BaseModel):
    """Seven distinct coverage indicators; market data NEVER implies filing coverage."""

    official_filings: CapabilityState
    financial_statements: CapabilityState
    banking_metrics: CapabilityState
    historical_prices: CapabilityState
    forecast_validation: CapabilityState
    risk_analysis: CapabilityState
    human_reviewed_facts: CapabilityState


class DashboardCompanySummary(BaseModel):
    company_id: str
    legal_issuer: str
    ticker: str
    sector: str
    is_banking_issuer: bool
    is_active: bool
    predecessor_company_id: str | None = None
    filings_extracted: int
    filings_registered: int
    filings_inaccessible: int
    facts_extracted: int
    human_verified_facts: int
    accounting_standards: list[str] = Field(default_factory=list)
    accounting_origins: list[str] = Field(default_factory=list)
    indicators: CoverageIndicators
    overall_quality_score: float | None = None
    quality_score_reason: str
    missing_data_notices: list[str] = Field(default_factory=list)


class DashboardSummaryResponse(BaseModel):
    phase: str = "phase-5.1-product-readiness"
    generated_at: str
    company_count: int
    companies: list[DashboardCompanySummary]
    overall_quality_score_policy: str = "No composite company-quality score is fabricated; each analytical pillar is reported separately."
    llm_used: bool = False
    zero_cost_compliant: bool = True


class UnifiedReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ticker: str = Field(min_length=1, max_length=32)
    financial_year: str = Field(default="FY2025-26", max_length=24)
    comparison_year: str = Field(default="FY2024-25", max_length=24)
    basis: Literal["consolidated", "standalone"] = "consolidated"
    evidence_query: str | None = Field(default=None, max_length=400)
    claims_to_verify: list[str] = Field(default_factory=list, max_length=6)
    forecast_run_ids: list[str] = Field(default_factory=list, max_length=5)
    risk_analysis_ids: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("ticker")
    @classmethod
    def norm_t(cls, v: str) -> str:
        return v.strip().upper()


class ReportSection(BaseModel):
    number: int
    key: str
    title: str
    status: CapabilityState
    data: dict[str, Any]
    warnings: list[str] = Field(default_factory=list)
    numeric_claims: list[NumericClaim] = Field(default_factory=list)
    upstream_snapshot_ids: list[str] = Field(default_factory=list)


class UnifiedResearchReport(BaseModel):
    research_id: str
    report_sha256: str
    content_sha256: str = ""
    reproducibility_status: ReproducibilityStatus = "PARTIALLY_REPRODUCIBLE"
    context: ResearchContext
    executive_summary: str
    overall_completeness: CapabilityState
    sections: list[ReportSection]
    all_numeric_claims: list[NumericClaim] = Field(default_factory=list)
    markdown: str
    disclaimer: str = (
        "Evidence-first research artifact assembled deterministically without an LLM. "
        "NOT personalized investment advice, NOT a buy/sell recommendation, and NOT a forecast guarantee."
    )
    llm_used: bool = False
    generated_at: str
