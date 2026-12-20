"""Candidate reranker: optional local CrossEncoder (BAAI/bge-reranker-v2-m3) or lexical reranker."""

import re
import time

from app.rag.schemas import RetrievedChunk

WORD_RE = re.compile(r"[a-z0-9]{2,}")


class PassageReranker:
    """Reranks top-k candidate chunks using local cross-encoder if available, else lexical scoring."""

    def __init__(self, *, cross_encoder_model: str = "BAAI/bge-reranker-v2-m3"):
        self.cross_encoder_model = cross_encoder_model
        self._encoder = None
        self._tried_load = False

    def _try_load_encoder(self):
        if self._tried_load:
            return self._encoder
        self._tried_load = True
        try:
            from sentence_transformers import CrossEncoder

            self._encoder = CrossEncoder(self.cross_encoder_model)
        except Exception:
            self._encoder = None
        return self._encoder

    def rerank(
        self,
        question: str,
        candidates: list[RetrievedChunk],
        *,
        top_k: int = 5,
        use_cross_encoder: bool = False,
    ) -> tuple[list[RetrievedChunk], str, float]:
        """Return (reranked_top_k, reranker_mode, rerank_ms)."""
        started = time.perf_counter()
        if not candidates:
            return [], "none", 0.0

        encoder = self._try_load_encoder() if use_cross_encoder else None
        if encoder is not None:
            pairs = [(question, f"{c.chunk.section}\n{c.chunk.text}") for c in candidates]
            raw_scores = encoder.predict(pairs)
            scored = [
                (float(s), idx, item) for idx, (s, item) in enumerate(zip(raw_scores, candidates))
            ]
            scored.sort(key=lambda x: (-x[0], x[1]))
            reranked = [
                RetrievedChunk(chunk=item.chunk, score=round(max(0.0, score), 4), rank=rank)
                for rank, (score, _, item) in enumerate(scored[:top_k], start=1)
            ]
            return (
                reranked,
                f"cross-encoder:{self.cross_encoder_model}",
                round((time.perf_counter() - started) * 1000, 2),
            )

        # Deterministic lightweight reranker (coverage + phrase proximity + base RRF score)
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
        return reranked, "lexical-reranker", elapsed
