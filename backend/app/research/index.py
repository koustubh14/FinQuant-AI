"""Multi-company persistent retrieval index reusing existing BM25, TF-IDF, FAISS, RRF, MMR & CrossEncoder."""

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.rag.dense_store import FaissDenseStore
from app.rag.generator import is_out_of_scope_temporal_query, is_prompt_injection
from app.rag.reranker import PassageReranker
from app.rag.retriever import (
    _bm25_scores,
    _normalize_scores,
    _tfidf_scores_and_matrix,
    mmr_select,
    reciprocal_rank_fusion,
    tokenize,
)
from app.rag.schemas import DocumentChunk, RetrievedChunk
from app.research.schemas import (
    DocumentManifestEntry,
    EvidenceLineage,
    IndexManifest,
    ResearchChunk,
    ResearchResultItem,
    ResearchSearchRequest,
    ResearchSearchResponse,
)

DATA_DIR = Path(__file__).resolve().parent / "data"
CORPUS_INDEX_PATH = DATA_DIR / "corpus_index.json"
MANIFEST_PATH = DATA_DIR / "source_manifest.json"
INDEX_MANIFEST_PATH = DATA_DIR / "index_manifest.json"


def _to_rag_chunk(rc: ResearchChunk) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=rc.chunk_id,
        ticker=rc.ticker,
        company=rc.legal_issuer,
        document_type=rc.document_type,
        fiscal_year=int(rc.financial_year.replace("FY", "").split("-")[0])
        if rc.financial_year.startswith("FY") and rc.financial_year[2:6].isdigit()
        else 2026,
        filing_date=rc.publication_date or "unknown",
        document_title=rc.document_id,
        section=rc.section,
        source_url=rc.source_url or "",
        page=rc.page_start,
        document_hash=rc.document_checksum or "unverified",
        chunk_index=rc.chunk_index,
        token_estimate=rc.token_estimate,
        is_table=(rc.chunk_type == "table"),
        text=rc.text,
    )


def expand_research_parent_context(
    chunk: ResearchChunk,
    pool: list[ResearchChunk],
    *,
    max_chars: int = 800,
) -> str | None:
    """Strict sibling/parent expansion: NEVER crosses company, entity, doc, period, or section."""
    siblings = [
        c
        for c in pool
        if c.company_id == chunk.company_id
        and c.legal_issuer == chunk.legal_issuer
        and c.document_id == chunk.document_id
        and c.financial_year == chunk.financial_year
        and c.section == chunk.section
        and c.chunk_id != chunk.chunk_id
        and (
            (chunk.parent_chunk_id is not None and c.parent_chunk_id == chunk.parent_chunk_id)
            or abs(c.chunk_index - chunk.chunk_index) == 1
        )
    ]
    if not siblings:
        return None
    siblings.sort(key=lambda c: c.chunk_index)
    joined = "\n...\n".join(
        f"[p.{c.page_start} | {c.chunk_id}] {c.text[:280]}" for c in siblings[:2]
    )
    return joined[:max_chars] + ("…" if len(joined) > max_chars else "")


class IndiaResearchIndex:
    """Multi-company, multi-year evidence index with strict metadata isolation & full lineage."""

    def __init__(
        self,
        *,
        corpus_path: Path = CORPUS_INDEX_PATH,
        manifest_path: Path = MANIFEST_PATH,
        index_manifest_path: Path = INDEX_MANIFEST_PATH,
        faiss_dir: Path | None = None,
        dense_model: str = "BAAI/bge-small-en-v1.5",
        reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        enable_neural_reranker: bool = True,
    ):
        self.corpus_path = corpus_path
        self.manifest_path = manifest_path
        self.index_manifest_path = index_manifest_path
        self.faiss_dir = faiss_dir
        self.dense_model = dense_model
        self.reranker_model = reranker_model
        self.enable_neural_reranker = enable_neural_reranker

        self.documents: list[DocumentManifestEntry] = []
        self.chunks: list[ResearchChunk] = []
        self.chunk_by_id: dict[str, ResearchChunk] = {}
        self.doc_by_id: dict[str, DocumentManifestEntry] = {}
        self.index_manifest: IndexManifest | None = None
        self.dense_store = (
            FaissDenseStore(faiss_dir, model_name=dense_model) if faiss_dir is not None else None
        )
        self.reranker = PassageReranker(cross_encoder_model=reranker_model)
        self.load()

    def load(self) -> None:
        if self.manifest_path.exists():
            raw_docs = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            self.documents = [DocumentManifestEntry.model_validate(d) for d in raw_docs]
            self.doc_by_id = {d.document_id: d for d in self.documents}
        if self.corpus_path.exists():
            raw_chunks = json.loads(self.corpus_path.read_text(encoding="utf-8"))
            self.chunks = [ResearchChunk.model_validate(c) for c in raw_chunks]
            self.chunk_by_id = {c.chunk_id: c for c in self.chunks}
        if self.index_manifest_path.exists():
            raw_im = json.loads(self.index_manifest_path.read_text(encoding="utf-8"))
            self.index_manifest = IndexManifest.model_validate(raw_im)

    def save(self, *, build_faiss: bool = False) -> IndexManifest:
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(
            json.dumps([d.model_dump() for d in self.documents], indent=2),
            encoding="utf-8",
        )
        self.corpus_path.write_text(
            json.dumps([c.model_dump() for c in self.chunks], indent=2),
            encoding="utf-8",
        )

        dense_ready = False
        emb_dim: int | None = None
        if build_faiss and self.dense_store is not None and self.chunks:
            rag_chunks = [_to_rag_chunk(c) for c in self.chunks]
            version = (
                f"india-phase1-{len(self.chunks)}-{datetime.now(timezone.utc).strftime('%Y%m%d')}"
            )
            meta = self.dense_store.build_and_save(rag_chunks, index_version=version)
            dense_ready = True
            emb_dim = int(meta["dimensions"])
        elif self.dense_store is not None and self.dense_store.load():
            dense_ready = True
            if self.dense_store.manifest:
                emb_dim = int(self.dense_store.manifest.get("dimensions") or 0) or None

        indexed_docs = [
            d
            for d in self.documents
            if d.extraction_status in {"extracted", "partial_ocr_required"}
        ]
        failed_docs = [
            d
            for d in self.documents
            if d.extraction_status in {"failed_download", "failed_extraction", "inaccessible"}
        ]
        manifest = IndexManifest(
            embedding_model=self.dense_model,
            embedding_dimension=emb_dim,
            reranker_model=self.reranker_model,
            retrieval_config={
                "rrf_k": 60,
                "candidate_k": 20,
                "mmr_lambda": 0.7,
                "min_score": 0.06,
                "hosted_llm_enabled": False,
            },
            index_created_at=datetime.now(timezone.utc).isoformat(),
            source_document_count=len(self.documents),
            indexed_document_count=len(indexed_docs),
            failed_document_count=len(failed_docs),
            indexed_chunk_count=len(self.chunks),
            dense_index_ready=dense_ready,
            companies_indexed=sorted({c.ticker for c in self.chunks}),
            financial_years_indexed=sorted({c.financial_year for c in self.chunks}),
        )
        self.index_manifest = manifest
        self.index_manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        return manifest

    def filter_chunks(
        self, request: ResearchSearchRequest
    ) -> tuple[list[ResearchChunk], list[str]]:
        tickers: list[str] = []
        if request.ticker:
            tickers.append(request.ticker)
        for peer in request.peer_tickers:
            if peer not in tickers:
                tickers.append(peer)

        results: list[ResearchChunk] = []
        years_set = {y.strip().upper() for y in request.financial_years if y.strip()}
        types_set = set(request.document_types)

        for c in self.chunks:
            if tickers and c.ticker.upper() not in tickers:
                continue
            if years_set and c.financial_year.upper() not in years_set:
                continue
            if types_set and c.document_type not in types_set:
                continue
            if request.reporting_basis != "all" and c.consolidated_or_standalone not in {
                request.reporting_basis,
                "both",
            }:
                continue
            results.append(c)
        return results, tickers

    def search(self, request: ResearchSearchRequest) -> ResearchSearchResponse:
        started = time.perf_counter()
        if is_prompt_injection(request.query):
            return ResearchSearchResponse(
                status="blocked",
                evidence_note="Query blocked by deterministic prompt-injection guard.",
                query=request.query,
                tickers_searched=[],
                filters_applied={},
                strategy_requested=request.strategy,
                dense_backend="unavailable",
                reranker_mode="none",
                candidates_considered=0,
                retrieval_ms=0.0,
                rerank_ms=0.0,
                results=[],
                warnings=["Blocked by deterministic prompt-injection guard."],
            )
        if is_out_of_scope_temporal_query(request.query):
            return ResearchSearchResponse(
                status="evidence_not_found",
                evidence_note=(
                    "Historical official filings cannot answer questions about future "
                    "stock prices or live/yesterday's intraday market data."
                ),
                query=request.query,
                tickers_searched=[request.ticker] if request.ticker else list(request.peer_tickers),
                filters_applied={},
                strategy_requested=request.strategy,
                dense_backend="unavailable",
                reranker_mode="none",
                candidates_considered=0,
                retrieval_ms=0.0,
                rerank_ms=0.0,
                results=[],
                warnings=["Abstained: query requests real-time or future market data."],
            )

        # Deterministic cross-entity mismatch guard: if the query explicitly asks for
        # another issuer's figures while strictly filtered to a single ticker (no peer_tickers),
        # abstain rather than returning the filtered issuer's unrelated text.
        if request.ticker and not request.peer_tickers:
            import re as _re

            target_upper = request.ticker.strip().upper()
            other_symbols = {
                "RELIANCE": r"\breliance\b",
                "HDFCBANK": r"\bhdfc\s+bank\b|\bhdfcbank\b",
                "TCS": r"\btcs\b|\btata\s+consultancy\b",
                "INFY": r"\binfosys\b|\binfy\b",
                "TMPV": r"\btmpv\b|\btmpvl\b|\bpassenger\s+vehicles?\s+jlr\b",
                "TMCV": r"\btmcv\b|\btml\s+commercial\b",
            }
            if _re.search(
                r"\bfiltered\s+(?:strictly\s+)?to\b|\bonly\s+for\b|\bstrictly\s+to\b",
                request.query,
                _re.I,
            ):
                for sym, pat in other_symbols.items():
                    if sym != target_upper and _re.search(pat, request.query, _re.I):
                        return ResearchSearchResponse(
                            status="evidence_not_found",
                            evidence_note=(
                                f"Cross-entity mismatch: query references {sym} disclosures "
                                f"while strictly filtered to {target_upper}. Use peer_tickers "
                                "for explicit multi-company comparisons."
                            ),
                            query=request.query,
                            tickers_searched=[target_upper],
                            filters_applied={"ticker": target_upper},
                            strategy_requested=request.strategy,
                            dense_backend="unavailable",
                            reranker_mode="none",
                            candidates_considered=0,
                            retrieval_ms=0.0,
                            rerank_ms=0.0,
                            results=[],
                            warnings=[
                                f"Abstained to prevent cross-entity confusion between {sym} and {target_upper}."
                            ],
                        )

        candidates, tickers = self.filter_chunks(request)
        filters = {
            "tickers": tickers,
            "financial_years": request.financial_years,
            "document_types": request.document_types,
            "reporting_basis": request.reporting_basis,
        }
        if not candidates:
            return ResearchSearchResponse(
                status="no_documents",
                evidence_note=(
                    "No indexed official documents matched the requested company/period/type filters. "
                    "Absence of indexed documents does not mean a disclosure does not exist."
                ),
                query=request.query,
                tickers_searched=tickers,
                filters_applied=filters,
                strategy_requested=request.strategy,
                dense_backend="unavailable",
                reranker_mode="none",
                candidates_considered=0,
                retrieval_ms=round((time.perf_counter() - started) * 1000, 2),
                rerank_ms=0.0,
                results=[],
            )

        texts = [f"{c.section} {c.table_title or ''}\n{c.text}" for c in candidates]
        q_tokens = tokenize(request.query)
        bm25_raw = _bm25_scores(q_tokens, [tokenize(t) for t in texts])
        tfidf_raw, doc_matrix = _tfidf_scores_and_matrix(request.query, texts)

        dense_scores: dict[str, float] | None = None
        dense_backend = "unavailable"
        if self.dense_store is not None and request.strategy in {
            "dense",
            "rrf",
            "rrf_mmr",
            "rrf_reranked",
        }:
            res = self.dense_store.score_candidates(request.query, [c.chunk_id for c in candidates])
            if res is not None:
                dense_scores, _ = res
                dense_backend = f"faiss:{self.dense_store.model_name}"

        pool_k = min(len(candidates), max(request.top_k, 20))
        picked_pairs: list[tuple[int, float]] = []

        if request.strategy == "dense" and dense_scores is not None:
            scores = [dense_scores.get(c.chunk_id, 0.0) for c in candidates]
            for idx in np.argsort(-np.asarray(scores)):
                i = int(idx)
                if scores[i] < 0.50:
                    continue
                picked_pairs.append((i, float(scores[i])))
                if len(picked_pairs) >= request.top_k:
                    break
        elif request.strategy == "bm25":
            norm = _normalize_scores(bm25_raw)
            for idx in np.argsort(-np.asarray(norm)):
                i = int(idx)
                if bm25_raw[i] <= 0.0 or norm[i] < 0.06 or tfidf_raw[i] < 0.025:
                    continue
                picked_pairs.append((i, float(norm[i])))
                if len(picked_pairs) >= request.top_k:
                    break
        elif request.strategy == "tfidf":
            for idx in np.argsort(-np.asarray(tfidf_raw)):
                i = int(idx)
                if tfidf_raw[i] < 0.05:
                    continue
                picked_pairs.append((i, float(tfidf_raw[i])))
                if len(picked_pairs) >= request.top_k:
                    break
        else:
            bm25_rank = [
                int(i) for i in np.argsort(-np.asarray(bm25_raw))[:pool_k] if bm25_raw[int(i)] > 0.0
            ]
            tfidf_rank = [
                int(i)
                for i in np.argsort(-np.asarray(tfidf_raw))[:pool_k]
                if tfidf_raw[int(i)] >= 0.025
            ]
            rankings = [bm25_rank, tfidf_rank]
            if dense_scores is not None:
                d_list = [dense_scores.get(c.chunk_id, 0.0) for c in candidates]
                d_rank = [
                    int(i)
                    for i in np.argsort(-np.asarray(d_list))[:pool_k]
                    if d_list[int(i)] >= 0.45
                ]
                if d_rank:
                    rankings.append(d_rank)
            fused = reciprocal_rank_fusion(rankings, rrf_k=60)
            if fused:
                max_f = max(fused.values())
                norm_map = {k: v / max_f for k, v in fused.items()}
                valid = [
                    i
                    for i, _ in sorted(fused.items(), key=lambda kv: -kv[1])
                    if norm_map[i] >= 0.06
                    and (
                        tfidf_raw[i] >= 0.025
                        or (
                            dense_scores is not None
                            and dense_scores.get(candidates[i].chunk_id, 0.0) >= 0.55
                        )
                    )
                ]
                if request.strategy == "rrf_mmr":
                    sel = mmr_select(
                        valid[:pool_k], norm_map, doc_matrix, top_k=request.top_k, lambda_mult=0.7
                    )
                    picked_pairs = [(i, norm_map[i]) for i in sel]
                else:
                    lim = pool_k if request.strategy == "rrf_reranked" else request.top_k
                    picked_pairs = [(i, norm_map[i]) for i in valid[:lim]]

        retrieval_ms = round((time.perf_counter() - started) * 1000, 2)
        rerank_ms = 0.0
        reranker_mode = "none"
        final_pairs = picked_pairs[: request.top_k]

        if request.strategy == "rrf_reranked" and picked_pairs:
            wrapped = [
                RetrievedChunk(chunk=_to_rag_chunk(candidates[i]), score=round(s, 4), rank=r)
                for r, (i, s) in enumerate(picked_pairs, start=1)
            ]
            reranked, reranker_mode, rerank_ms = self.reranker.rerank(
                request.query,
                wrapped,
                top_k=request.top_k,
                use_cross_encoder=self.enable_neural_reranker,
            )
            pos_by_id = {candidates[i].chunk_id: i for i, _ in picked_pairs}
            final_pairs = [(pos_by_id[item.chunk.chunk_id], item.score) for item in reranked]

        if not final_pairs:
            return ResearchSearchResponse(
                status="evidence_not_found",
                evidence_note=(
                    "No passages above the relevance threshold were found. "
                    "This does not prove the claim is false — further manual filing review is recommended."
                ),
                query=request.query,
                tickers_searched=tickers,
                filters_applied=filters,
                strategy_requested=request.strategy,
                dense_backend=dense_backend,
                reranker_mode=reranker_mode,
                candidates_considered=len(picked_pairs),
                retrieval_ms=retrieval_ms,
                rerank_ms=rerank_ms,
                results=[],
            )

        items: list[ResearchResultItem] = []
        years_seen: set[str] = set()
        for rank, (idx, score) in enumerate(final_pairs, start=1):
            c = candidates[idx]
            doc = self.doc_by_id.get(c.document_id)
            doc_title = doc.document_title if doc else c.document_id
            years_seen.add(c.financial_year)
            lineage = EvidenceLineage(
                query=request.query,
                chunk_id=c.chunk_id,
                parent_chunk_id=c.parent_chunk_id,
                section=c.section,
                subsection=c.subsection,
                page_start=c.page_start,
                page_end=c.page_end,
                document_id=c.document_id,
                document_title=doc_title,
                source_url=c.source_url,
                document_checksum=c.document_checksum,
                publication_date=c.publication_date,
                retrieved_at=c.retrieved_at,
            )
            items.append(
                ResearchResultItem(
                    chunk_id=c.chunk_id,
                    parent_chunk_id=c.parent_chunk_id,
                    company_id=c.company_id,
                    ticker=c.ticker,
                    legal_issuer=c.legal_issuer,
                    document_id=c.document_id,
                    document_title=doc_title,
                    document_type=c.document_type,
                    financial_year=c.financial_year,
                    reporting_period=c.reporting_period,
                    consolidated_or_standalone=c.consolidated_or_standalone,
                    section=c.section,
                    subsection=c.subsection,
                    page_start=c.page_start,
                    page_end=c.page_end,
                    chunk_type=c.chunk_type,
                    table_title=c.table_title,
                    units=c.units,
                    source_url=c.source_url,
                    score=round(score, 4),
                    rank=rank,
                    excerpt=c.text[:700] + ("…" if len(c.text) > 700 else ""),
                    parent_context=expand_research_parent_context(c, self.chunks),
                    lineage=lineage,
                )
            )

        warnings: list[str] = []
        if len(years_seen) > 1:
            warnings.append(
                f"Evidence spans multiple reporting periods ({', '.join(sorted(years_seen))}). "
                "Deterministic cross-period numerical comparison is not yet implemented in Phase 1."
            )
        if any(i.ticker in {"TATAMOTORS_LEGACY", "TMPV", "TMCV"} for i in items):
            warnings.append(
                "Tata Motors demerger effective 2025-10-01: TATAMOTORS_LEGACY (pre-demerger), "
                "TMPV (PV/EV/JLR, INE155A01022), and TMCV (Commercial Vehicles, INE1TAE01010) "
                "are distinct legal issuers — do not combine their disclosures without adjustment."
            )
        if any(
            (
                self.doc_by_id.get(i.document_id)
                and self.doc_by_id[i.document_id].source_subtype == "press_release"
            )
            for i in items
        ):
            warnings.append(
                "Results include a non-audited press release; do not treat press releases as audited financial statements."
            )

        status = "further_verification_required" if len(years_seen) > 1 else "evidence_found"
        note = (
            "Retrieved official disclosure evidence with full provenance lineage. "
            "No LLM generation used; deterministic numerical verification is planned for Phase 2."
        )
        return ResearchSearchResponse(
            status=status,  # type: ignore[arg-type]
            evidence_note=note,
            query=request.query,
            tickers_searched=tickers,
            filters_applied=filters,
            strategy_requested=request.strategy,
            dense_backend=dense_backend,
            reranker_mode=reranker_mode,
            llm_used=False,
            deterministic_calculation_available=False,
            candidates_considered=len(picked_pairs),
            retrieval_ms=retrieval_ms,
            rerank_ms=rerank_ms,
            results=items,
            warnings=warnings,
        )
