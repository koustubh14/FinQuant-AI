"""Hybrid retrieval: Okapi BM25, TF-IDF cosine, Reciprocal Rank Fusion (RRF), optional FAISS dense.

Pipeline for `rrf_reranked`:
  1. Metadata filter (ticker required, optional fiscal_year and document_type)
  2. Retrieve up to `candidate_k` (default 20) via BM25 + TF-IDF (+ optional FAISS dense)
  3. Fuse rankings using Reciprocal Rank Fusion (RRF, k=60)
  4. Rerank candidates (local cross-encoder if available, else lexical reranker)
  5. Return top 5-8 evidence passages
"""

import math
import re
import time
from collections import Counter

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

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


def _tfidf_scores(query: str, documents: list[str]) -> list[float]:
    if not documents or not query.strip():
        return [0.0] * len(documents)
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
        return [0.0] * len(documents)
    sims = cosine_similarity(query_vec, doc_matrix).ravel()
    return [float(max(0.0, s)) for s in sims]


def _normalize_scores(values: list[float]) -> list[float]:
    if not values:
        return []
    hi = max(values)
    if hi <= 0.0:
        return [0.0] * len(values)
    return [v / hi for v in values]


def reciprocal_rank_fusion(rankings: list[list[int]], *, rrf_k: int = 60) -> dict[int, float]:
    """Compute Reciprocal Rank Fusion (RRF) scores across one or more ranked index lists."""
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc_idx in enumerate(ranking, start=1):
            fused[doc_idx] = fused.get(doc_idx, 0.0) + (1.0 / (rrf_k + rank))
    return fused


class OptionalFaissDenseIndex:
    """Optional FAISS IndexFlatIP backed by local sentence-transformers (never paid APIs)."""

    def __init__(self, model_name: str = "BAAI/bge-m3"):
        self.model_name = model_name
        self.available = False
        self._model = None
        self._faiss = None

    def _ensure_loaded(self) -> bool:
        if self.available:
            return True
        try:
            import faiss
            from sentence_transformers import SentenceTransformer

            self._faiss = faiss
            self._model = SentenceTransformer(self.model_name)
            self.available = True
            return True
        except Exception:
            self.available = False
            return False

    def rank(self, query: str, documents: list[str], *, top_n: int = 20) -> list[int] | None:
        if not documents or not self._ensure_loaded():
            return None
        doc_vecs = self._model.encode(documents, normalize_embeddings=True)  # type: ignore[union-attr]
        q_vec = self._model.encode([query], normalize_embeddings=True)  # type: ignore[union-attr]
        doc_arr = np.asarray(doc_vecs, dtype=np.float32)
        q_arr = np.asarray(q_vec, dtype=np.float32)
        index = self._faiss.IndexFlatIP(doc_arr.shape[1])  # type: ignore[union-attr]
        index.add(doc_arr)
        _, indices = index.search(q_arr, min(top_n, len(documents)))
        return [int(i) for i in indices[0] if i >= 0]


class LexicalRetriever:
    """Retrieves filing chunks using BM25, TF-IDF, Hybrid, RRF, or RRF+Rerank."""

    def __init__(
        self,
        store: FilingChunkStore,
        *,
        default_strategy: RetrievalStrategy = "rrf_reranked",
        min_score: float = 0.08,
        candidate_k: int = 20,
        bm25_weight: float = 0.55,
        rrf_k: int = 60,
        reranker: PassageReranker | None = None,
        dense_index: OptionalFaissDenseIndex | None = None,
    ):
        self.store = store
        self.default_strategy = default_strategy
        self.min_score = min_score
        self.candidate_k = candidate_k
        self.bm25_weight = bm25_weight
        self.rrf_k = rrf_k
        self.reranker = reranker or PassageReranker()
        self.dense_index = dense_index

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
                ),
                elapsed,
                0.0,
            )

        texts = [_chunk_search_text(c) for c in candidates]
        query_tokens = tokenize(question)
        bm25_raw = _bm25_scores(query_tokens, [tokenize(t) for t in texts])
        tfidf_raw = _tfidf_scores(question, texts)
        dense_backend = "unavailable"
        pool_k = min(len(candidates), max(top_k, self.candidate_k))

        selected_candidates: list[RetrievedChunk] = []
        if active_strategy == "bm25":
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
            # RRF or RRF + Rerank: fuse top-20 BM25 + TF-IDF (+ optional FAISS dense)
            bm25_rank = [
                int(i) for i in np.argsort(-np.asarray(bm25_raw))[:pool_k] if bm25_raw[int(i)] > 0.0
            ]
            tfidf_rank = [
                int(i)
                for i in np.argsort(-np.asarray(tfidf_raw))[:pool_k]
                if tfidf_raw[int(i)] >= 0.03
            ]
            rankings = [bm25_rank, tfidf_rank]

            if self.dense_index is not None:
                dense_rank = self.dense_index.rank(question, texts, top_n=pool_k)
                if dense_rank:
                    rankings.append(dense_rank)
                    dense_backend = f"faiss:{self.dense_index.model_name}"

            fused = reciprocal_rank_fusion(rankings, rrf_k=self.rrf_k)
            if fused:
                max_rrf = max(fused.values())
                sorted_fused = sorted(fused.items(), key=lambda kv: -kv[1])
                limit = pool_k if active_strategy == "rrf_reranked" else top_k
                for doc_idx, score in sorted_fused:
                    norm_score = score / max_rrf if max_rrf > 0 else 0.0
                    if norm_score < self.min_score or tfidf_raw[doc_idx] < 0.03:
                        continue
                    selected_candidates.append(
                        RetrievedChunk(
                            chunk=candidates[doc_idx],
                            score=round(float(norm_score), 4),
                            rank=len(selected_candidates) + 1,
                        )
                    )
                    if len(selected_candidates) >= limit:
                        break

        retrieval_ms = round((time.perf_counter() - t0) * 1000, 2)
        rerank_ms = 0.0
        reranker_mode = "none"
        final_results = selected_candidates[:top_k]

        if active_strategy == "rrf_reranked" and selected_candidates:
            final_results, reranker_mode, rerank_ms = self.reranker.rerank(
                question,
                selected_candidates,
                top_k=top_k,
                use_cross_encoder=False,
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
        )
        return final_results, meta, retrieval_ms, rerank_ms
