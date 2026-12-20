"""Pydantic schemas for Phase 1 India-First Financial Evidence Intelligence."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentType = Literal[
    "annual_report",
    "quarterly_results",
    "corporate_announcement",
    "investor_presentation",
]
ReportingBasis = Literal["consolidated", "standalone", "both", "unknown"]
ChunkType = Literal["narrative", "table", "footnote", "other"]
ExtractionStatus = Literal[
    "pending",
    "downloaded",
    "extracted",
    "partial_ocr_required",
    "failed_download",
    "failed_extraction",
    "inaccessible",
    "pending_manual_url",
]
RetrievalStrategy = Literal[
    "bm25",
    "tfidf",
    "dense",
    "hybrid",
    "rrf",
    "rrf_mmr",
    "rrf_reranked",
]


class CorporateEvent(BaseModel):
    event_type: Literal["demerger", "merger", "name_change", "ticker_change", "listing"]
    effective_date: str
    record_date: str | None = None
    summary: str
    impact_note: str
    source_url: str | None = None


class CompanyRecord(BaseModel):
    company_id: str = Field(min_length=3, max_length=64)
    legal_issuer: str = Field(min_length=2, max_length=160)
    nse_symbol: str = Field(min_length=1, max_length=32)
    bse_code: str | None = None
    isin: str | None = None
    cin: str | None = None
    exchange: str = "NSE/BSE"
    sector: str
    industry: str
    official_ir_url: str
    official_exchange_urls: dict[str, str] = Field(default_factory=dict)
    aliases: list[str] = Field(default_factory=list)
    predecessor_company_id: str | None = None
    valid_from: str | None = None
    valid_until: str | None = None
    is_active: bool = True
    corporate_events: list[CorporateEvent] = Field(default_factory=list)
    identity_note: str | None = None


class DocumentManifestEntry(BaseModel):
    document_id: str
    company_id: str
    legal_issuer: str
    ticker: str
    exchange: str = "NSE/BSE"
    isin: str | None = None
    document_type: DocumentType
    source_subtype: str | None = None  # e.g., "press_release", "integrated_filing_ixbrl"
    is_audited: bool | None = None
    financial_year: str  # e.g. "FY2025-26"
    reporting_period_start: str | None = None
    reporting_period_end: str | None = None
    publication_date: str | None = None
    filing_date: str | None = None
    standalone_or_consolidated: ReportingBasis = "unknown"
    document_title: str
    source_url: str | None = None
    downloaded_at: str | None = None
    sha256_checksum: str | None = None
    original_file_path: str | None = None
    file_format: Literal["pdf", "html", "htm", "unknown"] = "unknown"
    page_count: int | None = None
    extracted_page_count: int = 0
    extraction_status: ExtractionStatus = "pending"
    extraction_method: str | None = None
    document_version: str = "1.0"
    empty_pages: list[int] = Field(default_factory=list)
    ocr_required_pages: list[int] = Field(default_factory=list)
    failed_pages: list[int] = Field(default_factory=list)
    failure_reason: str | None = None


class ExtractedPage(BaseModel):
    page_number: int = Field(ge=1)
    text: str
    section: str = "General"
    subsection: str | None = None
    tables: list[dict] = Field(default_factory=list)
    has_text: bool = True
    ocr_required: bool = False
    consolidated_or_standalone: ReportingBasis = "unknown"


class ResearchChunk(BaseModel):
    chunk_id: str
    parent_chunk_id: str | None = None
    company_id: str
    ticker: str
    legal_issuer: str
    financial_year: str
    reporting_period: str | None = None
    document_type: DocumentType
    document_id: str
    section: str
    subsection: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    source_url: str | None = None
    document_checksum: str | None = None
    extraction_method: str | None = None
    consolidated_or_standalone: ReportingBasis = "unknown"
    chunk_type: ChunkType = "narrative"
    table_title: str | None = None
    units: str | None = None
    chunk_index: int = Field(ge=0)
    token_estimate: int = Field(ge=1)
    text: str
    publication_date: str | None = None
    retrieved_at: str | None = None


class IndexManifest(BaseModel):
    corpus_version: str = "phase1-1.0"
    chunking_version: str = "finchunk-1.0"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int | None = None
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    retrieval_config: dict[str, str | int | float | bool] = Field(default_factory=dict)
    index_created_at: str
    source_document_count: int = 0
    indexed_document_count: int = 0
    failed_document_count: int = 0
    indexed_chunk_count: int = 0
    dense_index_ready: bool = False
    companies_indexed: list[str] = Field(default_factory=list)
    financial_years_indexed: list[str] = Field(default_factory=list)


class EvidenceLineage(BaseModel):
    query: str
    chunk_id: str
    parent_chunk_id: str | None = None
    section: str
    subsection: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    document_id: str
    document_title: str
    source_url: str | None = None
    document_checksum: str | None = None
    publication_date: str | None = None
    retrieved_at: str | None = None


class ResearchResultItem(BaseModel):
    chunk_id: str
    parent_chunk_id: str | None = None
    company_id: str
    ticker: str
    legal_issuer: str
    document_id: str
    document_title: str
    document_type: DocumentType
    financial_year: str
    reporting_period: str | None = None
    consolidated_or_standalone: ReportingBasis
    section: str
    subsection: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    chunk_type: ChunkType
    table_title: str | None = None
    units: str | None = None
    source_url: str | None = None
    score: float
    rank: int
    excerpt: str
    parent_context: str | None = None
    lineage: EvidenceLineage


class ResearchSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    query: str = Field(min_length=3, max_length=1000)
    ticker: str | None = Field(default=None, max_length=32)
    peer_tickers: list[str] = Field(default_factory=list, max_length=5)
    financial_years: list[str] = Field(default_factory=list, max_length=6)
    document_types: list[DocumentType] = Field(default_factory=list)
    reporting_basis: Literal["consolidated", "standalone", "all"] = "all"
    strategy: RetrievalStrategy = "rrf_reranked"
    top_k: int = Field(default=6, ge=1, le=12)

    @field_validator("query")
    @classmethod
    def clean_query(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Query must be at least 3 characters.")
        return cleaned

    @field_validator("ticker")
    @classmethod
    def normalize_ticker(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned or not all(ch.isalnum() or ch in ".-_" for ch in cleaned):
            raise ValueError("Invalid ticker symbol.")
        return cleaned

    @field_validator("peer_tickers")
    @classmethod
    def normalize_peers(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            sym = item.strip().upper()
            if not sym or not all(ch.isalnum() or ch in ".-_" for ch in sym):
                raise ValueError(f"Invalid peer ticker: {item}")
            if sym not in cleaned:
                cleaned.append(sym)
        return cleaned


class ResearchSearchResponse(BaseModel):
    status: Literal[
        "evidence_found",
        "evidence_not_found",
        "evidence_ambiguous",
        "further_verification_required",
        "no_documents",
        "blocked",
    ]
    evidence_note: str
    query: str
    tickers_searched: list[str]
    filters_applied: dict
    strategy_requested: RetrievalStrategy
    dense_backend: str
    reranker_mode: str
    llm_used: bool = False
    deterministic_calculation_available: bool = False
    candidates_considered: int
    retrieval_ms: float
    rerank_ms: float
    results: list[ResearchResultItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
