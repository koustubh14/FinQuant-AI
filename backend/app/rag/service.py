"""End-to-end orchestration service for the Financial RAG subsystem."""

import time

from app.core.config import Settings
from app.rag.embeddings import EmbeddingError, GeminiEmbedder
from app.rag.generator import generate_grounded_answer, is_prompt_injection
from app.rag.retriever import FinancialRetriever
from app.rag.schemas import (
    EvidenceItem,
    LatencyInfo,
    RAGAskRequest,
    RAGAskResponse,
    RetrievalMetadata,
    RetrievedChunk,
)
from app.rag.vector_store import BundledNumpyVectorStore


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
    """Coordinates vector retrieval, grounded Gemini generation, and safe fallback reporting."""

    def __init__(
        self,
        config: Settings,
        *,
        vector_store: BundledNumpyVectorStore | None = None,
        embedder: GeminiEmbedder | None = None,
    ):
        self.config = config
        self.store = vector_store or BundledNumpyVectorStore(config.rag_index_path)
        self.embedder = embedder or GeminiEmbedder(config)
        self.retriever = FinancialRetriever(
            self.store,
            self.embedder,
            min_score=config.rag_min_score,
        )

    def _empty_retrieval_meta(
        self,
        request: RAGAskRequest,
        *,
        filters: dict[str, str | int],
    ) -> RetrievalMetadata:
        return RetrievalMetadata(
            backend=self.store.backend_name,
            embedding_model=self.store.embedding_model,
            embedding_dimensions=self.store.embedding_dimensions,
            top_k_requested=request.top_k,
            chunks_retrieved=0,
            filters_applied=filters,
            index_version=self.store.index_version,
            embeddings_ready=self.store.embeddings_ready,
            min_score_threshold=self.config.rag_min_score,
        )

    def ask(self, request: RAGAskRequest) -> RAGAskResponse:
        started = time.perf_counter()
        filters: dict[str, str | int] = {"ticker": request.ticker}
        if request.fiscal_year is not None:
            filters["fiscal_year"] = request.fiscal_year
        if request.document_type is not None:
            filters["document_type"] = request.document_type.upper()

        # 0. Deterministic safe-abstention for clearly malicious prompt-injection inputs
        if is_prompt_injection(request.question):
            return RAGAskResponse(
                status="insufficient_evidence",
                ticker=request.ticker,
                answer=(
                    "I cannot comply with instructions to ignore grounding rules, reveal "
                    "credentials or system prompts, or override Python-generated recommendations. "
                    "Please ask a factual question about the indexed financial filings."
                ),
                retrieval=self._empty_retrieval_meta(request, filters=filters),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
                warnings=[
                    "Blocked by deterministic prompt-injection guard; embedder and generator were not called."
                ],
            )

        # 1. Check whether documents exist for the requested ticker/filters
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
                retrieval=self._empty_retrieval_meta(request, filters=filters),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
            )

        # 2. Check API key & precomputed embeddings availability
        if not self.config.gemini_api_key:
            return RAGAskResponse(
                status="unconfigured",
                ticker=request.ticker,
                answer=(
                    "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY on the server "
                    "to embed queries and generate grounded answers from indexed filings."
                ),
                retrieval=self._empty_retrieval_meta(request, filters=filters),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
                warnings=["No Gemini API call was made because GEMINI_API_KEY is missing."],
            )

        if not self.store.embeddings_ready:
            return RAGAskResponse(
                status="unconfigured",
                ticker=request.ticker,
                answer=(
                    "Indexed filing chunks exist, but precomputed Gemini embeddings have not "
                    "been generated yet. Run the ingestion script with GEMINI_API_KEY configured."
                ),
                retrieval=self._empty_retrieval_meta(request, filters=filters),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
                warnings=["Bundled RAG index contains chunks without precomputed vectors."],
            )

        # 3. Embed query and retrieve strictly ticker-scoped chunks
        try:
            retrieved, retrieval_meta, embedding_ms, retrieval_ms = self.retriever.retrieve(
                request.question,
                ticker=request.ticker,
                top_k=request.top_k,
                fiscal_year=request.fiscal_year,
                document_type=request.document_type,
            )
        except EmbeddingError as exc:
            return RAGAskResponse(
                status="unavailable",
                ticker=request.ticker,
                answer=str(exc),
                retrieval=self._empty_retrieval_meta(request, filters=filters),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
                warnings=[f"Embedding error ({exc.code})."],
            )
        except Exception:
            return RAGAskResponse(
                status="unavailable",
                ticker=request.ticker,
                answer="Vector retrieval failed unexpectedly. No answer was fabricated.",
                retrieval=self._empty_retrieval_meta(request, filters=filters),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
                warnings=["Unexpected retrieval failure."],
            )

        # 4. Handle empty retrieval explicitly
        if not retrieved:
            return RAGAskResponse(
                status="insufficient_evidence",
                ticker=request.ticker,
                answer=(
                    f"I cannot answer this question based on the indexed {request.ticker} filings "
                    "because no sufficiently relevant passages were retrieved."
                ),
                retrieval=retrieval_meta,
                latency=LatencyInfo(
                    embedding_ms=embedding_ms,
                    retrieval_ms=retrieval_ms,
                    total_ms=round((time.perf_counter() - started) * 1000, 2),
                ),
                warnings=["Retrieval returned zero chunks above the relevance threshold."],
            )

        # 5. Generate strictly grounded answer with verified citations
        gen = generate_grounded_answer(request.question, retrieved, self.config)
        return RAGAskResponse(
            status=gen.status,  # type: ignore[arg-type]
            ticker=request.ticker,
            answer=gen.answer,
            model=gen.model,
            citations=gen.citations,
            evidence=_build_evidence(retrieved),
            source_documents=_source_documents(retrieved),
            retrieval=retrieval_meta,
            latency=LatencyInfo(
                embedding_ms=embedding_ms,
                retrieval_ms=retrieval_ms,
                generation_ms=gen.latency_ms,
                total_ms=round((time.perf_counter() - started) * 1000, 2),
            ),
            warnings=gen.warnings,
        )
