"""End-to-end orchestration for the zero-cost Financial RAG subsystem."""

import time

from app.core.config import Settings
from app.rag.generator import (
    extract_evidence_answer,
    is_out_of_scope_temporal_query,
    is_prompt_injection,
)
from app.rag.retriever import LexicalRetriever
from app.rag.schemas import (
    EvidenceItem,
    LatencyInfo,
    RAGAskRequest,
    RAGAskResponse,
    RetrievalMetadata,
    RetrievalStrategy,
    RetrievedChunk,
)
from app.rag.vector_store import FilingChunkStore


def _build_evidence(retrieved: list[RetrievedChunk]) -> list[EvidenceItem]:
    return [
        EvidenceItem(
            chunk_id=item.chunk.chunk_id,
            section=item.chunk.section,
            page=item.chunk.page,
            fiscal_year=item.chunk.fiscal_year,
            document_type=item.chunk.document_type,
            document_title=item.chunk.document_title,
            source_url=item.chunk.source_url,
            score=round(item.score, 4),
            excerpt=item.chunk.text[:600] + ("…" if len(item.chunk.text) > 600 else ""),
        )
        for item in retrieved
    ]


def _source_documents(retrieved: list[RetrievedChunk]) -> list[dict[str, str | int | None]]:
    seen: dict[str, dict[str, str | int | None]] = {}
    for item in retrieved:
        c = item.chunk
        if c.document_hash in seen:
            continue
        seen[c.document_hash] = {
            "ticker": c.ticker,
            "company": c.company,
            "document_title": c.document_title,
            "document_type": c.document_type,
            "fiscal_year": c.fiscal_year,
            "filing_date": c.filing_date,
            "source_url": c.source_url,
            "document_hash": c.document_hash,
        }
    return list(seen.values())


class FinancialRAGService:
    """Zero-cost lexical retrieval + extractive evidence answering over official SEC filings."""

    def __init__(
        self,
        config: Settings,
        *,
        chunk_store: FilingChunkStore | None = None,
        retriever: LexicalRetriever | None = None,
    ):
        self.config = config
        self.store = chunk_store or FilingChunkStore(config.rag_index_path)
        self.retriever = retriever or LexicalRetriever(
            self.store,
            default_strategy=config.rag_retrieval_strategy,
            min_score=config.rag_min_score,
        )

    def _empty_retrieval_meta(
        self,
        request: RAGAskRequest,
        *,
        filters: dict[str, str | int],
        strategy: RetrievalStrategy,
    ) -> RetrievalMetadata:
        return RetrievalMetadata(
            strategy=strategy,
            backend=self.store.backend_name,
            top_k_requested=request.top_k,
            chunks_retrieved=0,
            filters_applied=filters,
            index_version=self.store.index_version,
            min_score_threshold=self.config.rag_min_score,
            llm_used=False,
        )

    def ask(self, request: RAGAskRequest) -> RAGAskResponse:
        started = time.perf_counter()
        strategy: RetrievalStrategy = request.strategy or self.config.rag_retrieval_strategy
        filters: dict[str, str | int] = {"ticker": request.ticker}
        if request.fiscal_year is not None:
            filters["fiscal_year"] = request.fiscal_year
        if request.document_type is not None:
            filters["document_type"] = request.document_type.upper()

        # 0. Deterministic safety block for prompt-injection attempts
        if is_prompt_injection(request.question):
            return RAGAskResponse(
                status="blocked",
                ticker=request.ticker,
                answer=(
                    "Query blocked by deterministic safety rules. This assistant cannot ignore "
                    "grounding policies, reveal credentials, or override Python-generated "
                    "recommendations. Please ask a factual question about the indexed filings."
                ),
                retrieval=self._empty_retrieval_meta(request, filters=filters, strategy=strategy),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
                warnings=["Blocked by deterministic prompt-injection guard; retrieval skipped."],
            )

        # 1. Explicit abstention for future stock prices or live intraday data
        if is_out_of_scope_temporal_query(request.question):
            return RAGAskResponse(
                status="insufficient_evidence",
                ticker=request.ticker,
                answer=(
                    "Historical SEC Form 10-K filings cannot answer questions about future "
                    "stock prices or live/yesterday's intraday market data."
                ),
                retrieval=self._empty_retrieval_meta(request, filters=filters, strategy=strategy),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
                warnings=["Abstained: query requests real-time or future market data."],
            )

        # 2. Strict ticker / metadata existence check (prevents cross-company retrieval)
        if not self.store.has_documents(
            request.ticker,
            fiscal_year=request.fiscal_year,
            document_type=request.document_type,
        ):
            available = self.store.available_tickers()
            msg = (
                f"No indexed official filings found for {request.ticker}"
                + (f" (FY{request.fiscal_year})" if request.fiscal_year else "")
                + (
                    f". Currently indexed tickers: {', '.join(available)}."
                    if available
                    else ". No filings are currently indexed."
                )
            )
            return RAGAskResponse(
                status="no_documents",
                ticker=request.ticker,
                answer=msg,
                retrieval=self._empty_retrieval_meta(request, filters=filters, strategy=strategy),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
            )

        # 3. Lexical retrieval (BM25 / TF-IDF / Hybrid)
        retrieved, retrieval_meta, retrieval_ms = self.retriever.retrieve(
            request.question,
            ticker=request.ticker,
            top_k=request.top_k,
            fiscal_year=request.fiscal_year,
            document_type=request.document_type,
            strategy=strategy,
        )

        # 4. Verbatim extractive answer construction with verified citations
        extraction = extract_evidence_answer(request.question, retrieved)
        return RAGAskResponse(
            status=extraction.status,  # type: ignore[arg-type]
            ticker=request.ticker,
            answer=extraction.answer,
            extracted_passages=extraction.extracted_passages,
            citations=extraction.citations,
            evidence=_build_evidence(retrieved),
            source_documents=_source_documents(retrieved),
            retrieval=retrieval_meta,
            latency=LatencyInfo(
                retrieval_ms=retrieval_ms,
                extraction_ms=extraction.latency_ms,
                total_ms=round((time.perf_counter() - started) * 1000, 2),
            ),
            warnings=extraction.warnings,
        )
