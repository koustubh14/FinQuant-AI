"""Pydantic schemas for FinQuant AI Financial RAG (RRF + Rerank + SiliconFlow Qwen3-8B)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RetrievalStrategy = Literal["bm25", "tfidf", "dense", "hybrid", "rrf", "rrf_mmr", "rrf_reranked"]


class FilingMetadata(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    company: str = Field(min_length=1, max_length=120)
    cik: str | None = None
    document_type: str = Field(default="10-K", min_length=1, max_length=32)
    fiscal_year: int = Field(ge=1990, le=2100)
    filing_date: str = Field(min_length=8, max_length=20)
    period_end: str | None = None
    accession_number: str | None = None
    source_url: str = Field(min_length=8, max_length=500)
    document_title: str = Field(min_length=1, max_length=240)
    document_hash: str = Field(min_length=16, max_length=128)
    schema_version: str = "2.0"

    @field_validator("ticker")
    @classmethod
    def normalize_ticker(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("Ticker is required.")
        return cleaned


class DocumentSection(BaseModel):
    section_id: str
    section_title: str
    text: str
    page: int | None = None
    is_table: bool = False


class DocumentChunk(BaseModel):
    chunk_id: str
    ticker: str
    company: str
    document_type: str
    fiscal_year: int
    filing_date: str
    document_title: str
    section: str
    source_url: str
    page: int | None = None
    document_hash: str
    chunk_index: int = Field(ge=0)
    token_estimate: int = Field(ge=1)
    is_table: bool = False
    text: str
    schema_version: str = "2.0"

    @field_validator("ticker")
    @classmethod
    def normalize_ticker(cls, value: str) -> str:
        return value.strip().upper()


class RetrievedChunk(BaseModel):
    chunk: DocumentChunk
    score: float = Field(ge=0.0)
    rank: int = Field(ge=1)


class Citation(BaseModel):
    chunk_id: str
    ticker: str
    document_title: str
    document_type: str
    fiscal_year: int
    filing_date: str
    section: str
    page: int | None = None
    source_url: str
    score: float
    verified: bool = True


class EvidenceItem(BaseModel):
    chunk_id: str
    section: str
    page: int | None = None
    fiscal_year: int
    document_type: str
    document_title: str
    source_url: str
    score: float
    excerpt: str
    parent_context: str | None = None


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class RetrievalMetadata(BaseModel):
    strategy: RetrievalStrategy
    backend: str = "local-lexical-index"
    dense_backend: str = "unavailable"
    reranker_mode: str = "none"
    candidates_considered: int = 0
    top_k_requested: int
    chunks_retrieved: int
    filters_applied: dict[str, str | int]
    index_version: str | None = None
    min_score_threshold: float | None = None
    llm_used: bool = False
    llm_model: str | None = None
    verified_free_only: bool = True


class LatencyInfo(BaseModel):
    retrieval_ms: float = 0.0
    rerank_ms: float = 0.0
    generation_ms: float = 0.0
    extraction_ms: float = 0.0
    total_ms: float = 0.0


class RAGAskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ticker: str = Field(min_length=1, max_length=20)
    question: str = Field(min_length=3, max_length=1000)
    fiscal_year: int | None = Field(default=None, ge=1990, le=2100)
    document_type: str | None = Field(default=None, max_length=32)
    top_k: int = Field(default=5, ge=1, le=8)
    strategy: RetrievalStrategy | None = None
    use_llm: bool | None = None

    @field_validator("ticker")
    @classmethod
    def normalize_ticker(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned or not all(ch.isalnum() or ch in ".-" for ch in cleaned):
            raise ValueError("A valid ticker symbol is required.")
        return cleaned

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Question must be at least 3 characters.")
        return cleaned


class RAGAskResponse(BaseModel):
    status: Literal[
        "answered",
        "insufficient_evidence",
        "no_documents",
        "blocked",
    ]
    answer_mode: Literal["siliconflow_llm", "extractive_fallback", "extractive"] = "extractive"
    confidence: Literal["high", "medium", "low", "none"] = "none"
    abstained: bool = False
    conflicting_disclosures: list[str] = Field(default_factory=list)
    ticker: str
    answer: str
    extracted_passages: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    source_documents: list[dict[str, str | int | None]] = Field(default_factory=list)
    retrieval: RetrievalMetadata
    latency: LatencyInfo
    token_usage: TokenUsage | None = None
    warnings: list[str] = Field(default_factory=list)


class RAGIndexDocument(BaseModel):
    schema_version: str = "2.0"
    index_version: str
    created_at: str
    filing: FilingMetadata
    chunks: list[DocumentChunk]
