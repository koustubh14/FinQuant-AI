"""Unified Phase 5 ResearchContext contract and 8-section deterministic report schemas."""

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


class ResearchContext(BaseModel):
    """Common immutable context contract shared across Phases 1–5."""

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
    forecast_run_ids: list[str] = Field(default_factory=list)
    risk_analysis_ids: list[str] = Field(default_factory=list)
    configuration_version: str = "phase5-1.0.0"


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


class UnifiedReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ticker: str = Field(min_length=1, max_length=32)
    financial_year: str = Field(default="FY2025-26", max_length=24)
    comparison_year: str = Field(default="FY2024-25", max_length=24)
    basis: Literal["consolidated", "standalone"] = "consolidated"
    evidence_query: str | None = Field(default=None, max_length=400)
    claims_to_verify: list[str] = Field(default_factory=list, max_length=6)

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


class UnifiedResearchReport(BaseModel):
    research_id: str
    report_sha256: str
    context: ResearchContext
    executive_summary: str
    overall_completeness: CapabilityState
    sections: list[ReportSection]
    markdown: str
    disclaimer: str = (
        "Evidence-first research artifact assembled deterministically without an LLM. "
        "NOT personalized investment advice, NOT a buy/sell recommendation, and NOT a forecast guarantee."
    )
    llm_used: bool = False
    generated_at: str
