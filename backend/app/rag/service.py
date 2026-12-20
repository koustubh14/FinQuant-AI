"""Zero-cost RAG orchestration: BM25 + TF-IDF + FAISS + RRF + MMR/CrossEncoder + Extractive default.

Hosted SiliconFlow LLM is STRICTLY disabled by default and NEVER called unless both:
  - FINQUANT_RAG_ENABLE_LLM=true
  - FINQUANT_SILICONFLOW_VERIFIED_FREE=true
  - SILICONFLOW_API_KEY is configured
No paid fallback provider is ever invoked.
"""

import time

from app.core.config import Settings
from app.rag.dense_store import FaissDenseStore
from app.rag.generator import (
    detect_conflicting_disclosures,
    extract_evidence_answer,
    is_out_of_scope_temporal_query,
    is_prompt_injection,
    verify_citations,
)
from app.rag.llm import SiliconFlowClient, SiliconFlowError
from app.rag.reranker import PassageReranker
from app.rag.retriever import LexicalRetriever, expand_parent_context
from app.rag.schemas import (
    DocumentChunk,
    EvidenceItem,
    LatencyInfo,
    RAGAskRequest,
    RAGAskResponse,
    RetrievalMetadata,
    RetrievalStrategy,
    RetrievedChunk,
)
from app.rag.vector_store import FilingChunkStore


def _build_evidence(
    retrieved: list[RetrievedChunk],
    all_chunks: list[DocumentChunk],
) -> list[EvidenceItem]:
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
            parent_context=expand_parent_context(item.chunk, all_chunks),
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
    """Zero-cost local hybrid RAG service with optional gated SiliconFlow provider."""

    def __init__(
        self,
        config: Settings,
        *,
        chunk_store: FilingChunkStore | None = None,
        dense_store: FaissDenseStore | None = None,
        retriever: LexicalRetriever | None = None,
        llm_client: SiliconFlowClient | None = None,
    ):
        self.config = config
        self.store = chunk_store or FilingChunkStore(config.rag_index_path)
        self.dense_store = dense_store or FaissDenseStore(
            config.rag_faiss_dir,
            model_name=config.rag_dense_model,
        )
        self.reranker = PassageReranker(cross_encoder_model=config.rag_reranker_model)
        self.retriever = retriever or LexicalRetriever(
            self.store,
            default_strategy=config.rag_retrieval_strategy,
            min_score=config.rag_min_score,
            candidate_k=config.rag_candidate_k,
            mmr_lambda=config.rag_mmr_lambda,
            use_neural_reranker=config.rag_enable_neural_reranker,
            reranker=self.reranker,
            dense_store=self.dense_store,
        )
        self.llm = llm_client or SiliconFlowClient(config)

    @property
    def hosted_llm_allowed(self) -> bool:
        """True ONLY when explicitly enabled AND verified free AND key configured."""
        return (
            self.config.rag_enable_llm
            and self.config.siliconflow_verified_free
            and self.llm.configured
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
            dense_backend="unavailable",
            reranker_mode="none",
            candidates_considered=0,
            top_k_requested=request.top_k,
            chunks_retrieved=0,
            filters_applied=filters,
            index_version=self.store.index_version,
            min_score_threshold=self.config.rag_min_score,
            llm_used=False,
            verified_free_only=True,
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
                answer_mode="extractive",
                confidence="none",
                abstained=True,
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
                answer_mode="extractive",
                confidence="none",
                abstained=True,
                ticker=request.ticker,
                answer=(
                    "Historical SEC Form 10-K filings cannot answer questions about future "
                    "stock prices or live/yesterday's intraday market data."
                ),
                retrieval=self._empty_retrieval_meta(request, filters=filters, strategy=strategy),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
                warnings=["Abstained: query requests real-time or future market data."],
            )

        # 2. Strict ticker / metadata existence check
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
                answer_mode="extractive",
                confidence="none",
                abstained=True,
                ticker=request.ticker,
                answer=msg,
                retrieval=self._empty_retrieval_meta(request, filters=filters, strategy=strategy),
                latency=LatencyInfo(total_ms=round((time.perf_counter() - started) * 1000, 2)),
            )

        # 3. Pre-filtered retrieval (BM25 / TF-IDF / FAISS Dense / RRF / MMR / CrossEncoder)
        retrieved, retrieval_meta, retrieval_ms, rerank_ms = self.retriever.retrieve(
            request.question,
            ticker=request.ticker,
            top_k=request.top_k,
            fiscal_year=request.fiscal_year,
            document_type=request.document_type,
            strategy=strategy,
        )

        # 4. Abstain immediately if no relevant evidence was retrieved
        if not retrieved:
            return RAGAskResponse(
                status="insufficient_evidence",
                answer_mode="extractive",
                confidence="none",
                abstained=True,
                ticker=request.ticker,
                answer=(
                    "No sufficiently relevant passages were found in the indexed filings to answer "
                    "this question."
                ),
                retrieval=retrieval_meta,
                latency=LatencyInfo(
                    retrieval_ms=retrieval_ms,
                    rerank_ms=rerank_ms,
                    total_ms=round((time.perf_counter() - started) * 1000, 2),
                ),
                warnings=["Retrieval returned zero chunks above the relevance threshold."],
            )

        conflicts = detect_conflicting_disclosures(retrieved)
        evidence_items = _build_evidence(retrieved, self.store.chunks)
        sources = _source_documents(retrieved)

        # 5. Optional hosted SiliconFlow LLM — strictly gated for ₹0 compliance
        request_wants_llm = (
            self.config.rag_enable_llm if request.use_llm is None else request.use_llm
        )
        fallback_reason: str | None = None
        if request_wants_llm and not self.config.siliconflow_verified_free:
            fallback_reason = (
                "Hosted SiliconFlow generation is disabled by zero-cost compliance "
                "(FINQUANT_SILICONFLOW_VERIFIED_FREE=false). Showing evidence-extracted passages."
            )
        elif request_wants_llm and self.hosted_llm_allowed:
            try:
                gen = self.llm.generate(request.question, retrieved)
                citations, cite_warnings = verify_citations(
                    gen.cited_chunk_ids,
                    gen.answer,
                    retrieved,
                )
                retrieval_meta.llm_used = True
                retrieval_meta.llm_model = self.llm.model
                warnings = list(cite_warnings)
                if gen.malformed:
                    warnings.append(
                        "Model output was not valid JSON; citation verification limited."
                    )
                all_conflicts = list(dict.fromkeys([*conflicts, *gen.conflicting_disclosures]))
                return RAGAskResponse(
                    status="insufficient_evidence" if gen.abstain else "answered",
                    answer_mode="siliconflow_llm",
                    confidence=gen.confidence,  # type: ignore[arg-type]
                    abstained=gen.abstain,
                    conflicting_disclosures=all_conflicts,
                    ticker=request.ticker,
                    answer=gen.answer,
                    citations=citations,
                    evidence=evidence_items,
                    source_documents=sources,
                    retrieval=retrieval_meta,
                    latency=LatencyInfo(
                        retrieval_ms=retrieval_ms,
                        rerank_ms=rerank_ms,
                        generation_ms=gen.latency_ms,
                        total_ms=round((time.perf_counter() - started) * 1000, 2),
                    ),
                    token_usage=gen.token_usage,
                    warnings=warnings,
                )
            except SiliconFlowError as exc:
                fallback_reason = (
                    f"SiliconFlow unavailable ({exc.code}, HTTP {exc.status_code}): {exc} "
                    "Showing deterministic evidence-extracted passages instead."
                )

        # 6. Default zero-cost grounded extractive response
        extraction = extract_evidence_answer(request.question, retrieved)
        warnings = list(extraction.warnings)
        if fallback_reason:
            warnings.insert(0, fallback_reason)
            answer_mode = "extractive_fallback"
        else:
            answer_mode = "extractive"

        return RAGAskResponse(
            status=extraction.status,  # type: ignore[arg-type]
            answer_mode=answer_mode,  # type: ignore[arg-type]
            confidence="medium" if extraction.citations else "none",
            abstained=extraction.status != "answered",
            conflicting_disclosures=conflicts,
            ticker=request.ticker,
            answer=extraction.answer,
            extracted_passages=extraction.extracted_passages,
            citations=extraction.citations,
            evidence=evidence_items,
            source_documents=sources,
            retrieval=retrieval_meta,
            latency=LatencyInfo(
                retrieval_ms=retrieval_ms,
                rerank_ms=rerank_ms,
                extraction_ms=extraction.latency_ms,
                total_ms=round((time.perf_counter() - started) * 1000, 2),
            ),
            warnings=warnings,
        )
