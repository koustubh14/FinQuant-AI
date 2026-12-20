"""Zero-cost lexical retrieval: Okapi BM25, TF-IDF cosine similarity, and Hybrid ranker.

Supports strict metadata filtering (ticker required, optional fiscal_year and document_type)
with zero external API calls, zero embeddings, and fully deterministic scoring.
"""

import math
import re
import time
from collections import Counter

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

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
    """Include section heading alongside chunk text so section-level queries match cleanly."""
    return f"{chunk.section}\n{chunk.text}"


def _bm25_scores(
    query_tokens: list[str],
    docs_tokens: list[list[str]],
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[float]:
    """Compute Okapi BM25 scores for each document against query_tokens."""
    n_docs = len(docs_tokens)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs

    doc_lens = [len(d) for d in docs_tokens]
    avgdl = sum(doc_lens) / n_docs if n_docs > 0 else 1.0
    avgdl = max(avgdl, 1.0)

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
    """Compute TF-IDF cosine similarity scores using scikit-learn."""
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
    """Min-max normalize positive scores into [0, 1] while preserving all-zero lists."""
    if not values:
        return []
    hi = max(values)
    if hi <= 0.0:
        return [0.0] * len(values)
    return [v / hi for v in values]


class LexicalRetriever:
    """Retrieves top-k filing chunks via BM25, TF-IDF, or Hybrid lexical fusion."""

    def __init__(
        self,
        store: FilingChunkStore,
        *,
        default_strategy: RetrievalStrategy = "hybrid",
        min_score: float = 0.08,
        bm25_weight: float = 0.55,
    ):
        self.store = store
        self.default_strategy = default_strategy
        self.min_score = min_score
        self.bm25_weight = bm25_weight

    def retrieve(
        self,
        question: str,
        *,
        ticker: str,
        top_k: int = 5,
        fiscal_year: int | None = None,
        document_type: str | None = None,
        strategy: RetrievalStrategy | None = None,
    ) -> tuple[list[RetrievedChunk], RetrievalMetadata, float]:
        """Return (ranked_chunks, retrieval_metadata, retrieval_ms)."""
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
                    top_k_requested=top_k,
                    chunks_retrieved=0,
                    filters_applied=filters,
                    index_version=self.store.index_version,
                    min_score_threshold=self.min_score,
                    llm_used=False,
                ),
                elapsed,
            )

        texts = [_chunk_search_text(c) for c in candidates]
        query_tokens = tokenize(question)

        if active_strategy == "bm25":
            raw_scores = _bm25_scores(query_tokens, [tokenize(t) for t in texts])
            # Normalize relative to maximum possible term-weighted score for stable thresholding
            norm_scores = _normalize_scores(raw_scores)
            # Zero out chunks with zero raw BM25 match
            final_scores = [ns if rs > 0 else 0.0 for rs, ns in zip(raw_scores, norm_scores)]
        elif active_strategy == "tfidf":
            final_scores = _tfidf_scores(question, texts)
        else:
            bm25_raw = _bm25_scores(query_tokens, [tokenize(t) for t in texts])
            tfidf_raw = _tfidf_scores(question, texts)
            if max(bm25_raw, default=0.0) <= 0.0 and max(tfidf_raw, default=0.0) <= 0.0:
                final_scores = [0.0] * len(candidates)
            else:
                bm25_norm = _normalize_scores(bm25_raw)
                tfidf_norm = _normalize_scores(tfidf_raw)
                # Gate by actual lexical signal so completely unrelated queries abstain
                w = self.bm25_weight
                final_scores = [
                    (w * b + (1.0 - w) * t) if (raw_b > 0.0 or raw_t >= self.min_score) else 0.0
                    for raw_b, raw_t, b, t in zip(bm25_raw, tfidf_raw, bm25_norm, tfidf_norm)
                ]

        # Enforce minimum raw lexical overlap to avoid returning noise on out-of-domain queries
        if active_strategy == "bm25":
            # Require at least one genuine query token match and normalized threshold
            bm25_check = _bm25_scores(query_tokens, [tokenize(t) for t in texts])
            raw_tfidf = _tfidf_scores(question, texts)
            order = np.argsort(-np.asarray(final_scores))
            selected: list[RetrievedChunk] = []
            for idx in order:
                score = float(final_scores[int(idx)])
                if score < self.min_score or bm25_check[int(idx)] <= 0.0:
                    continue
                if raw_tfidf[int(idx)] < 0.03:
                    continue
                selected.append(
                    RetrievedChunk(
                        chunk=candidates[int(idx)],
                        score=round(score, 4),
                        rank=len(selected) + 1,
                    )
                )
                if len(selected) >= max(1, top_k):
                    break
        else:
            raw_tfidf = (
                final_scores if active_strategy == "tfidf" else _tfidf_scores(question, texts)
            )
            order = np.argsort(-np.asarray(final_scores))
            selected = []
            for idx in order:
                score = float(final_scores[int(idx)])
                if score < self.min_score or raw_tfidf[int(idx)] < 0.04:
                    continue
                selected.append(
                    RetrievedChunk(
                        chunk=candidates[int(idx)],
                        score=round(score, 4),
                        rank=len(selected) + 1,
                    )
                )
                if len(selected) >= max(1, top_k):
                    break

        elapsed = round((time.perf_counter() - t0) * 1000, 2)
        meta = RetrievalMetadata(
            strategy=active_strategy,
            backend=self.store.backend_name,
            top_k_requested=top_k,
            chunks_retrieved=len(selected),
            filters_applied=filters,
            index_version=self.store.index_version,
            min_score_threshold=self.min_score,
            llm_used=False,
        )
        return selected, meta, elapsed
