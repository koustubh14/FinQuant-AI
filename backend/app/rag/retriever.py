"""Metadata-filtered semantic retriever with strict cross-company isolation."""

import time
from typing import Protocol

from app.rag.schemas import RetrievalMetadata, RetrievedChunk
from app.rag.vector_store import VectorStore


class QueryEmbedder(Protocol):
    model: str
    dimensions: int

    def embed_query(self, question: str) -> list[float]: ...


class FinancialRetriever:
    """Retrieves top-k filing chunks strictly scoped to the requested ticker."""

    def __init__(self, store: VectorStore, embedder: QueryEmbedder, *, min_score: float = 0.25):
        self.store = store
        self.embedder = embedder
        self.min_score = min_score

    def retrieve(
        self,
        question: str,
        *,
        ticker: str,
        top_k: int = 5,
        fiscal_year: int | None = None,
        document_type: str | None = None,
    ) -> tuple[list[RetrievedChunk], RetrievalMetadata, float, float]:
        """Return (filtered_chunks, retrieval_metadata, embedding_ms, retrieval_ms)."""
        normalized_ticker = ticker.strip().upper()
        filters: dict[str, str | int] = {"ticker": normalized_ticker}
        if fiscal_year is not None:
            filters["fiscal_year"] = fiscal_year
        if document_type is not None:
            filters["document_type"] = document_type.strip().upper()

        t0 = time.perf_counter()
        query_vector = self.embedder.embed_query(question)
        embedding_ms = round((time.perf_counter() - t0) * 1000, 2)

        t1 = time.perf_counter()
        raw_results = self.store.query(
            query_vector,
            ticker=normalized_ticker,
            top_k=top_k,
            fiscal_year=fiscal_year,
            document_type=document_type,
        )
        retrieval_ms = round((time.perf_counter() - t1) * 1000, 2)

        # Defense-in-depth: strictly enforce ticker isolation and minimum score threshold
        filtered = [
            item
            for item in raw_results
            if item.chunk.ticker.upper() == normalized_ticker and item.score >= self.min_score
        ]
        # Re-rank sequentially after filtering
        ranked = [
            RetrievedChunk(chunk=item.chunk, score=item.score, rank=idx)
            for idx, item in enumerate(filtered, start=1)
        ]

        meta = RetrievalMetadata(
            backend=self.store.backend_name,
            embedding_model=self.store.embedding_model,
            embedding_dimensions=self.store.embedding_dimensions,
            top_k_requested=top_k,
            chunks_retrieved=len(ranked),
            filters_applied=filters,
            index_version=self.store.index_version,
            embeddings_ready=self.store.embeddings_ready,
            min_score_threshold=self.min_score,
        )
        return ranked, meta, embedding_ms, retrieval_ms
