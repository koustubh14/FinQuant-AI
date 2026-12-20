"""Hybrid retrieval: BM25, TF-IDF, local FAISS dense, RRF, MMR diversity, CrossEncoder reranking,
and parent-child context expansion.

Strict guarantees:
- Metadata filters (`ticker`, optional `fiscal_year` and `document_type`) are applied BEFORE retrieval.
- Zero paid API calls; dense retrieval uses local sentence-transformers + persisted FAISS index.
- Neural reranking is reported honestly separately from lexical overlap reranking.
"""

import math
import re
import time
from collections import Counter
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.rag.dense_store import FaissDenseStore
from app.rag.reranker import PassageReranker
from app.rag.schemas import DocumentChunk, RetrievalMetadata, RetrievalStrategy, RetrievedChunk
from app.rag.vector_store import FilingChunkStore

TOKEN_RE = re.compile(r"[a-z0-9]+(?:['’-][a-z0-9]+)?")

STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "much",
        "of",
        "on",
        "or",
        "s",
        "say",
        "such",
        "that",
        "the",
        "their",
        "there",
        "these",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
    }
)


def tokenize(text: str) -> list[str]:
    """Deterministic lowercase tokenizer removing common English stopwords."""
    lowered = text.lower().replace("\u2019", "'")
    return [tok for tok in TOKEN_RE.findall(lowered) if tok not in STOPWORDS and len(tok) > 1]


def _chunk_search_text(chunk: DocumentChunk) -> str:
    return f"{chunk.section}\n{chunk.text}"


def _bm25_scores(
    query_tokens: list[str],
    docs_tokens: list[list[str]],
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[float]:
    n_docs = len(docs_tokens)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs

    doc_lens = [len(d) for d in docs_tokens]
    avgdl = max(sum(doc_lens) / n_docs if n_docs > 0 else 1.0, 1.0)

    df: Counter[str] = Counter()
    tf_list: list[Counter[str]] = []
    for tokens in docs_tokens:
        counts = Counter(tokens)
        tf_list.append(counts)
        for term in counts:
            df[term] += 1

    unique_query = set(query_tokens)
    scores: list[float] = []
    for doc_idx, counts in enumerate(tf_list):
        dl = doc_lens[doc_idx]
        score = 0.0
        for term in unique_query:
            tf = counts.get(term, 0)
            if tf == 0:
                continue
            term_df = df[term]
            idf = math.log(1.0 + (n_docs - term_df + 0.5) / (term_df + 0.5))
            denom = tf + k1 * (1.0 - b + b * (dl / avgdl))
            score += idf * ((tf * (k1 + 1.0)) / max(denom, 1e-9))
        scores.append(score)
    return scores


def _tfidf_scores_and_matrix(query: str, documents: list[str]):
    if not documents or not query.strip():
        return [0.0] * len(documents), None
    vectorizer = TfidfVectorizer(
        lowercase=True,
        stop_words=list(STOPWORDS),
        ngram_range=(1, 2),
        sublinear_tf=True,
        token_pattern=r"(?u)\b[a-zA-Z0-9][a-zA-Z0-9'’-]+\b",
    )
    try:
        doc_matrix = vectorizer.fit_transform(documents)
        query_vec = vectorizer.transform([query])
    except ValueError:
        return [0.0] * len(documents), None
    sims = cosine_similarity(query_vec, doc_matrix).ravel()
    return [float(max(0.0, s)) for s in sims], doc_matrix


def _normalize_scores(values: list[float]) -> list[float]:
    if not values:
        return []
    hi = max(values)
    if hi <= 0.0:
        return [0.0] * len(values)
    return [v / hi for v in values]


def reciprocal_rank_fusion(rankings: list[list[int]], *, rrf_k: int = 60) -> dict[int, float]:
    """Fuse multiple ranked index lists via Reciprocal Rank Fusion (RRF)."""
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc_idx in enumerate(ranking, start=1):
            fused[doc_idx] = fused.get(doc_idx, 0.0) + (1.0 / (rrf_k + rank))
    return fused


def mmr_select(
    candidate_indices: list[int],
    relevance_scores: dict[int, float],
    doc_matrix: Any,
    *,
    top_k: int = 5,
    lambda_mult: float = 0.7,
) -> list[int]:
    """Select diverse top-k passages using Maximal Marginal Relevance (MMR)."""
    if not candidate_indices or top_k <= 0:
        return []
    if doc_matrix is None or len(candidate_indices) <= 1:
        return candidate_indices[:top_k]

    sub = doc_matrix[candidate_indices]
    sim_matrix = cosine_similarity(sub)
    pos_map = {doc_idx: pos for pos, doc_idx in enumerate(candidate_indices)}

    selected: list[int] = []
    remaining = list(candidate_indices)
    while remaining and len(selected) < top_k:
        best_doc = remaining[0]
        best_val = -1e9
        for doc_idx in remaining:
            rel = relevance_scores.get(doc_idx, 0.0)
            if not selected:
                mmr = rel
            else:
                max_sim = max(float(sim_matrix[pos_map[doc_idx], pos_map[s]]) for s in selected)
                mmr = lambda_mult * rel - (1.0 - lambda_mult) * max_sim
            if mmr > best_val:
                best_val = mmr
                best_doc = doc_idx
        selected.append(best_doc)
        remaining.remove(best_doc)
    return selected


def expand_parent_context(
    chunk: DocumentChunk,
    pool: list[DocumentChunk],
    *,
    max_chars: int = 700,
) -> str | None:
    """Return adjacent sibling passage context strictly within the SAME ticker, FY, doc, and section."""
    siblings = [
        c
        for c in pool
        if c.ticker == chunk.ticker
        and c.fiscal_year == chunk.fiscal_year
        and c.document_hash == chunk.document_hash
        and c.section == chunk.section
        and c.chunk_id != chunk.chunk_id
        and abs(c.chunk_index - chunk.chunk_index) == 1
    ]
    if not siblings:
        return None
    siblings.sort(key=lambda c: c.chunk_index)
    pieces = [f"[{c.chunk_id}] {c.text[:320]}" for c in siblings]
    joined = "\n...\n".join(pieces)
    return joined[:max_chars] + ("…" if len(joined) > max_chars else "")


class LexicalRetriever:
    """Unified retriever supporting BM25, TF-IDF, FAISS Dense, Hybrid, RRF, RRF+MMR, and RRF+Rerank."""

    def __init__(
        self,
        store: FilingChunkStore,
        *,
        default_strategy: RetrievalStrategy = "rrf_reranked",
        min_score: float = 0.08,
        candidate_k: int = 20,
        bm25_weight: float = 0.55,
        rrf_k: int = 60,
        mmr_lambda: float = 0.7,
        use_neural_reranker: bool = True,
        reranker: PassageReranker | None = None,
        dense_store: FaissDenseStore | None = None,
    ):
        self.store = store
        self.default_strategy = default_strategy
        self.min_score = min_score
        self.candidate_k = candidate_k
        self.bm25_weight = bm25_weight
        self.rrf_k = rrf_k
        self.mmr_lambda = mmr_lambda
        self.use_neural_reranker = use_neural_reranker
        self.reranker = reranker or PassageReranker()
        self.dense_store = dense_store

    def retrieve(
        self,
        question: str,
        *,
        ticker: str,
        top_k: int = 5,
        fiscal_year: int | None = None,
        document_type: str | None = None,
        strategy: RetrievalStrategy | None = None,
    ) -> tuple[list[RetrievedChunk], RetrievalMetadata, float, float]:
        """Return (ranked_chunks, retrieval_metadata, retrieval_ms, rerank_ms)."""
        active_strategy: RetrievalStrategy = strategy or self.default_strategy
        normalized_ticker = ticker.strip().upper()
        filters: dict[str, str | int] = {"ticker": normalized_ticker}
        if fiscal_year is not None:
            filters["fiscal_year"] = fiscal_year
        if document_type is not None:
            filters["document_type"] = document_type.strip().upper()

        t0 = time.perf_counter()
        # STRICT PRE-RETRIEVAL METADATA FILTERING (prevents cross-company & cross-FY mixing)
        candidates = self.store.filter_chunks(
            ticker=normalized_ticker,
            fiscal_year=fiscal_year,
            document_type=document_type,
        )
        if not candidates:
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            return (
                [],
                RetrievalMetadata(
                    strategy=active_strategy,
                    backend=self.store.backend_name,
                    dense_backend="unavailable",
                    reranker_mode="none",
                    candidates_considered=0,
                    top_k_requested=top_k,
                    chunks_retrieved=0,
                    filters_applied=filters,
                    index_version=self.store.index_version,
                    min_score_threshold=self.min_score,
                    llm_used=False,
                    verified_free_only=True,
                ),
                elapsed,
                0.0,
            )

        texts = [_chunk_search_text(c) for c in candidates]
        query_tokens = tokenize(question)
        bm25_raw = _bm25_scores(query_tokens, [tokenize(t) for t in texts])
        tfidf_raw, doc_matrix = _tfidf_scores_and_matrix(question, texts)

        dense_scores: dict[str, float] | None = None
        dense_backend = "unavailable"
        if self.dense_store is not None and active_strategy in {
            "dense",
            "rrf",
            "rrf_mmr",
            "rrf_reranked",
        }:
            scored_dense = self.dense_store.score_candidates(
                question, [c.chunk_id for c in candidates]
            )
            if scored_dense is not None:
                dense_scores, _ = scored_dense
                dense_backend = f"faiss:{self.dense_store.model_name}"

        pool_k = min(len(candidates), max(top_k, self.candidate_k))
        selected_candidates: list[RetrievedChunk] = []

        if active_strategy == "dense":
            if dense_scores is not None:
                dense_list = [dense_scores.get(c.chunk_id, 0.0) for c in candidates]
                order = np.argsort(-np.asarray(dense_list))
                for idx in order:
                    i = int(idx)
                    # Require meaningful semantic cosine similarity (BGE-small-en-v1.5 baseline)
                    if dense_list[i] < max(0.55, self.min_score):
                        continue
                    selected_candidates.append(
                        RetrievedChunk(
                            chunk=candidates[i],
                            score=round(float(dense_list[i]), 4),
                            rank=len(selected_candidates) + 1,
                        )
                    )
                    if len(selected_candidates) >= top_k:
                        break
        elif active_strategy == "bm25":
            bm25_norm = _normalize_scores(bm25_raw)
            order = np.argsort(-np.asarray(bm25_norm))
            for idx in order:
                i = int(idx)
                if bm25_raw[i] <= 0.0 or bm25_norm[i] < self.min_score or tfidf_raw[i] < 0.03:
                    continue
                selected_candidates.append(
                    RetrievedChunk(
                        chunk=candidates[i],
                        score=round(float(bm25_norm[i]), 4),
                        rank=len(selected_candidates) + 1,
                    )
                )
                if len(selected_candidates) >= top_k:
                    break
        elif active_strategy == "tfidf":
            order = np.argsort(-np.asarray(tfidf_raw))
            for idx in order:
                i = int(idx)
                if tfidf_raw[i] < max(self.min_score, 0.04):
                    continue
                selected_candidates.append(
                    RetrievedChunk(
                        chunk=candidates[i],
                        score=round(float(tfidf_raw[i]), 4),
                        rank=len(selected_candidates) + 1,
                    )
                )
                if len(selected_candidates) >= top_k:
                    break
        elif active_strategy == "hybrid":
            bm25_norm = _normalize_scores(bm25_raw)
            tfidf_norm = _normalize_scores(tfidf_raw)
            w = self.bm25_weight
            combined = [
                (w * b + (1.0 - w) * t) if (rb > 0.0 or rt >= self.min_score) else 0.0
                for rb, rt, b, t in zip(bm25_raw, tfidf_raw, bm25_norm, tfidf_norm)
            ]
            order = np.argsort(-np.asarray(combined))
            for idx in order:
                i = int(idx)
                if combined[i] < self.min_score or tfidf_raw[i] < 0.04:
                    continue
                selected_candidates.append(
                    RetrievedChunk(
                        chunk=candidates[i],
                        score=round(float(combined[i]), 4),
                        rank=len(selected_candidates) + 1,
                    )
                )
                if len(selected_candidates) >= top_k:
                    break
        else:
            # RRF, RRF+MMR, or RRF+Rerank
            bm25_rank = [
                int(i) for i in np.argsort(-np.asarray(bm25_raw))[:pool_k] if bm25_raw[int(i)] > 0.0
            ]
            tfidf_rank = [
                int(i)
                for i in np.argsort(-np.asarray(tfidf_raw))[:pool_k]
                if tfidf_raw[int(i)] >= 0.03
            ]
            rankings = [bm25_rank, tfidf_rank]

            if dense_scores is not None:
                dense_list = [dense_scores.get(c.chunk_id, 0.0) for c in candidates]
                dense_rank = [
                    int(i)
                    for i in np.argsort(-np.asarray(dense_list))[:pool_k]
                    if dense_list[int(i)] >= 0.45
                ]
                if dense_rank:
                    rankings.append(dense_rank)

            fused = reciprocal_rank_fusion(rankings, rrf_k=self.rrf_k)
            if fused:
                max_rrf = max(fused.values())
                sorted_fused = sorted(fused.items(), key=lambda kv: -kv[1])
                norm_map = {
                    doc_idx: (score / max_rrf if max_rrf > 0 else 0.0)
                    for doc_idx, score in sorted_fused
                }
                # Gate candidates against real lexical OR dense signal
                valid_indices = [
                    doc_idx
                    for doc_idx, _ in sorted_fused
                    if norm_map[doc_idx] >= self.min_score
                    and (
                        tfidf_raw[doc_idx] >= 0.03
                        or (
                            dense_scores is not None
                            and dense_scores.get(candidates[doc_idx].chunk_id, 0.0) >= 0.58
                        )
                    )
                ]

                if active_strategy == "rrf_mmr":
                    diverse_indices = mmr_select(
                        valid_indices[:pool_k],
                        norm_map,
                        doc_matrix,
                        top_k=top_k,
                        lambda_mult=self.mmr_lambda,
                    )
                    for rank, doc_idx in enumerate(diverse_indices, start=1):
                        selected_candidates.append(
                            RetrievedChunk(
                                chunk=candidates[doc_idx],
                                score=round(float(norm_map[doc_idx]), 4),
                                rank=rank,
                            )
                        )
                else:
                    limit = pool_k if active_strategy == "rrf_reranked" else top_k
                    for doc_idx in valid_indices[:limit]:
                        selected_candidates.append(
                            RetrievedChunk(
                                chunk=candidates[doc_idx],
                                score=round(float(norm_map[doc_idx]), 4),
                                rank=len(selected_candidates) + 1,
                            )
                        )

        retrieval_ms = round((time.perf_counter() - t0) * 1000, 2)
        rerank_ms = 0.0
        reranker_mode = "none"
        final_results = selected_candidates[:top_k]

        if active_strategy == "rrf_reranked" and selected_candidates:
            final_results, reranker_mode, rerank_ms = self.reranker.rerank(
                question,
                selected_candidates,
                top_k=top_k,
                use_cross_encoder=self.use_neural_reranker,
            )

        meta = RetrievalMetadata(
            strategy=active_strategy,
            backend=self.store.backend_name,
            dense_backend=dense_backend,
            reranker_mode=reranker_mode,
            candidates_considered=len(selected_candidates),
            top_k_requested=top_k,
            chunks_retrieved=len(final_results),
            filters_applied=filters,
            index_version=self.store.index_version,
            min_score_threshold=self.min_score,
            llm_used=False,
            verified_free_only=True,
        )
        return final_results, meta, retrieval_ms, rerank_ms
