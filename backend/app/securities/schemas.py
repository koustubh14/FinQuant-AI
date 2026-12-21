"""Typed Pydantic schemas for the Indian NSE + BSE Security Master."""

from typing import Literal

from pydantic import BaseModel, Field

ExchangeCode = Literal["NSE", "BSE", "NSE/BSE"]
MarketSegment = Literal["MAINBOARD", "SME"]
InstrumentType = Literal[
    "ordinary_equity",
    "partly_paid_equity",
    "rights_entitlement",
    "etf",
    "mutual_fund",
    "reit",
    "invit",
    "debt",
    "preference",
    "warrant",
    "sgb",
    "other",
]
ListingStatus = Literal["active", "suspended", "delisted", "historical"]


class ExchangeListing(BaseModel):
    exchange: Literal["NSE", "BSE"]
    symbol: str
    scrip_code: str | None = None
    series: str | None = None
    segment: MarketSegment = "MAINBOARD"
    listing_status: ListingStatus = "active"
    listing_date: str | None = None
    delisting_date: str | None = None
    yahoo_symbol: str


class SecurityRecord(BaseModel):
    security_id: str
    issuer_id: str
    legal_name: str
    display_name: str
    nse_symbol: str | None = None
    bse_symbol: str | None = None
    bse_scrip_code: str | None = None
    isin: str | None = None
    exchange: ExchangeCode
    series: str | None = None
    instrument_type: InstrumentType = "ordinary_equity"
    security_type: str = "EQ"
    market_segment: MarketSegment = "MAINBOARD"
    listing_status: ListingStatus = "active"
    is_active: bool = True
    is_sme: bool = False
    listing_date: str | None = None
    delisting_date: str | None = None
    face_value: float | None = None
    sector: str | None = None
    industry: str | None = None
    aliases: list[str] = Field(default_factory=list)
    previous_symbols: list[str] = Field(default_factory=list)
    previous_names: list[str] = Field(default_factory=list)
    predecessor_id: str | None = None
    successor_ids: list[str] = Field(default_factory=list)
    listings: list[ExchangeListing] = Field(default_factory=list)
    source: str
    source_version: str
    last_verified_at: str


class SourceProvenance(BaseModel):
    name: str
    url: str
    status: Literal["ok", "failed", "skipped", "local_import"]
    record_count: int = 0
    http_status: int | None = None
    error: str | None = None
    retrieved_at: str
    licensing_note: str


class SecuritySnapshotMetadata(BaseModel):
    snapshot_version: str
    generated_at: str
    checksum_sha256: str
    total_records: int
    excluded_non_equity_count: int = 0
    duplicate_records_merged: int = 0
    sources: list[SourceProvenance] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class SecurityMasterSnapshot(BaseModel):
    metadata: SecuritySnapshotMetadata
    securities: list[SecurityRecord]


class SecurityResearchCoverage(BaseModel):
    in_research_corpus: bool = False
    company_id: str | None = None
    filings_registered: int = 0
    filings_extracted: int = 0
    facts_extracted: int = 0
    human_verified_facts: int = 0
    accounting_basis: list[str] = Field(default_factory=list)
    official_ir_url: str | None = None
    status_label: str = "Not yet indexed"


class SecuritySummary(SecurityRecord):
    market_data_provider: str = "yahoo_dev_yfinance"
    market_data_supported: bool = True
    commercial_use_licensed: bool = False
    research_coverage: SecurityResearchCoverage = Field(default_factory=SecurityResearchCoverage)


class SecurityListResponse(BaseModel):
    items: list[SecuritySummary]
    total_matching: int
    limit: int
    next_cursor: str | None = None
    snapshot_version: str
    last_synced_at: str


class SecuritySearchResponse(BaseModel):
    query: str
    results: list[SecuritySummary]
    total_matching: int
    snapshot_version: str


class SecurityStatsResponse(BaseModel):
    snapshot_version: str
    checksum_sha256: str
    last_synced_at: str
    age_days: int
    is_stale: bool
    stale_threshold_days: int = 14
    total_securities: int
    unique_issuers: int
    active_ordinary_equities: int
    nse_listed_count: int
    bse_listed_count: int
    nse_only_count: int
    bse_only_count: int
    dual_listed_count: int
    mainboard_count: int
    sme_count: int
    suspended_or_historical_count: int
    excluded_non_equity_count: int
    missing_isin_count: int
    research_covered_issuers: int
    filings_indexed_issuers: int
    facts_indexed_issuers: int
    market_data_provider: str = "yahoo_dev_yfinance"
    commercial_use_licensed: bool = False
    market_data_available_count: int | None = None
    market_data_note: str = "Market-data availability is checked lazily per visible page/selection to avoid mass provider calls."
    sources: list[SourceProvenance] = Field(default_factory=list)
