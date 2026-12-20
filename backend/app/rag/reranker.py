"""Candidate reranker: actual local CrossEncoder OR clearly labeled lexical overlap reranker.

Never labels lexical reranking as neural reranking.
Default neural model: `cross-encoder/ms-marco-MiniLM-L-6-v2` (~90 MB, CPU-friendly).
"""

import re
import time
from typing import Any

from app.rag.schemas import RetrievedChunk

WORD_RE = re.compile(r"[a-z0-9]{2,}")


class PassageReranker:
    """Reranks candidate chunks with local CrossEncoder when enabled & installed."""

    def __init__(
        self,
        *,
        cross_encoder_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        device: str = "cpu",
    ):
        self.cross_encoder_model = cross_encoder_model
        self.device = device
        self._encoder: Any = None
        self._tried_load = False
        self.model_load_ms: float = 0.0

    def _try_load_encoder(self) -> Any:
        if self._tried_load:
            return self._encoder
        self._tried_load = True
        try:
            from sentence_transformers import CrossEncoder

            t0 = time.perf_counter()
            self._encoder = CrossEncoder(self.cross_encoder_model, device=self.device)
            self.model_load_ms = round((time.perf_counter() - t0) * 1000, 2)
        except Exception:
            self._encoder = None
        return self._encoder

    def rerank(
        self,
        question: str,
        candidates: list[RetrievedChunk],
        *,
        top_k: int = 5,
        use_cross_encoder: bool = True,
    ) -> tuple[list[RetrievedChunk], str, float]:
        """Return (reranked_top_k, honest_reranker_mode, rerank_ms)."""
        if not candidates:
            return [], "none", 0.0

        encoder = self._try_load_encoder() if use_cross_encoder else None
        if encoder is not None:
            started = time.perf_counter()
            pairs = [(question, f"{c.chunk.section}\n{c.chunk.text}") for c in candidates]
            raw_scores = encoder.predict(pairs)
            # Sigmoid-normalize unbounded MiniLM logits into (0, 1) for readable scoring
            import math

            norm_scores = [
                1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, float(s))))) for s in raw_scores
            ]
            scored = [
                (norm_scores[idx], float(raw_scores[idx]), idx, item)
                for idx, item in enumerate(candidates)
            ]
            scored.sort(key=lambda x: (-x[1], x[2]))
            reranked = [
                RetrievedChunk(chunk=item.chunk, score=round(prob, 4), rank=rank)
                for rank, (prob, _, _, item) in enumerate(scored[:top_k], start=1)
            ]
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return reranked, f"neural-cross-encoder:{self.cross_encoder_model}", elapsed

        # Explicitly labeled NON-NEURAL fallback
        started = time.perf_counter()
        q_lower = question.lower()
        q_terms = set(WORD_RE.findall(q_lower))
        q_bigrams = {
            f"{words[i]} {words[i + 1]}"
            for words in [WORD_RE.findall(q_lower)]
            for i in range(len(words) - 1)
        }

        scored_items: list[tuple[float, int, RetrievedChunk]] = []
        for idx, item in enumerate(candidates):
            doc_lower = f"{item.chunk.section}\n{item.chunk.text}".lower()
            doc_terms = set(WORD_RE.findall(doc_lower))
            term_coverage = len(q_terms & doc_terms) / max(1, len(q_terms))
            bigram_hits = sum(1 for bg in q_bigrams if bg in doc_lower)
            bigram_bonus = min(0.25, 0.08 * bigram_hits)
            combined = 0.55 * term_coverage + bigram_bonus + 0.45 * min(1.0, item.score)
            scored_items.append((combined, idx, item))

        scored_items.sort(key=lambda x: (-x[0], x[1]))
        reranked = [
            RetrievedChunk(chunk=item.chunk, score=round(score, 4), rank=rank)
            for rank, (score, _, item) in enumerate(scored_items[:top_k], start=1)
        ]
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        return reranked, "lexical-overlap-reranker", elapsed
