"""Vector store abstractions: local ChromaDB + immutable bundled NumPy/JSON index for Vercel."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

import numpy as np

from app.rag.schemas import DocumentChunk, FilingMetadata, RAGIndexDocument, RetrievedChunk


class VectorStore(Protocol):
    backend_name: str
    index_version: str | None
    embeddings_ready: bool
    embedding_model: str
    embedding_dimensions: int | None

    def available_tickers(self) -> list[str]: ...

    def query(
        self,
        query_vector: list[float],
        *,
        ticker: str,
        top_k: int = 5,
        fiscal_year: int | None = None,
        document_type: str | None = None,
    ) -> list[RetrievedChunk]: ...


def _cosine_similarities(matrix: np.ndarray, vector: np.ndarray) -> np.ndarray:
    """Compute cosine similarity between each row in matrix and vector safely."""
    vec_norm = float(np.linalg.norm(vector))
    if vec_norm == 0.0 or matrix.size == 0:
        return np.zeros(matrix.shape[0], dtype=np.float32)
    row_norms = np.linalg.norm(matrix, axis=1)
    safe_norms = np.where(row_norms == 0.0, 1.0, row_norms)
    scores = (matrix @ vector) / (safe_norms * vec_norm)
    scores = np.where(row_norms == 0.0, 0.0, scores)
    return np.clip(scores, -1.0, 1.0)


class BundledNumpyVectorStore:
    """Read-only, immutable vector store backed by a versioned JSON artifact.

    Designed specifically for Vercel serverless functions where the deployment filesystem
    is read-only and ChromaDB native persistence is unnecessary.
    """

    backend_name = "bundled-numpy-index"

    def __init__(self, index_path: Path):
        self.index_path = index_path
        self.index_version: str | None = None
        self.embedding_model: str = "gemini-embedding-001"
        self.embedding_dimensions: int | None = None
        self.embeddings_ready: bool = False
        self.chunks: list[DocumentChunk] = []
        self._vectors: np.ndarray | None = None
        self._load()

    def _load(self) -> None:
        if not self.index_path.exists():
            return
        raw = json.loads(self.index_path.read_text(encoding="utf-8"))
        doc = RAGIndexDocument.model_validate(raw)
        self.index_version = doc.index_version
        self.embedding_model = doc.embedding_model
        self.embedding_dimensions = doc.embedding_dimensions
        self.chunks = doc.chunks
        if doc.embeddings_present and len(doc.embeddings) == len(doc.chunks) and doc.chunks:
            self._vectors = np.asarray(doc.embeddings, dtype=np.float32)
            self.embeddings_ready = True
            if self.embedding_dimensions is None:
                self.embedding_dimensions = int(self._vectors.shape[1])

    def available_tickers(self) -> list[str]:
        return sorted({c.ticker.upper() for c in self.chunks})

    def has_documents(
        self,
        ticker: str,
        *,
        fiscal_year: int | None = None,
        document_type: str | None = None,
    ) -> bool:
        target = ticker.strip().upper()
        for chunk in self.chunks:
            if chunk.ticker != target:
                continue
            if fiscal_year is not None and chunk.fiscal_year != fiscal_year:
                continue
            if document_type is not None and chunk.document_type.upper() != document_type.upper():
                continue
            return True
        return False

    def query(
        self,
        query_vector: list[float],
        *,
        ticker: str,
        top_k: int = 5,
        fiscal_year: int | None = None,
        document_type: str | None = None,
    ) -> list[RetrievedChunk]:
        if not self.embeddings_ready or self._vectors is None or not self.chunks:
            return []

        target_ticker = ticker.strip().upper()
        candidate_indices = [
            idx
            for idx, chunk in enumerate(self.chunks)
            if chunk.ticker == target_ticker
            and (fiscal_year is None or chunk.fiscal_year == fiscal_year)
            and (
                document_type is None
                or chunk.document_type.upper() == document_type.strip().upper()
            )
        ]
        if not candidate_indices:
            return []

        q_vec = np.asarray(query_vector, dtype=np.float32)
        if q_vec.shape[0] != self._vectors.shape[1]:
            raise ValueError(
                f"Query embedding dimension ({q_vec.shape[0]}) does not match "
                f"index dimension ({self._vectors.shape[1]})."
            )

        sub_matrix = self._vectors[candidate_indices]
        scores = _cosine_similarities(sub_matrix, q_vec)
        order = np.argsort(-scores)[: max(1, top_k)]
        results: list[RetrievedChunk] = []
        for rank, local_idx in enumerate(order, start=1):
            chunk_idx = candidate_indices[int(local_idx)]
            results.append(
                RetrievedChunk(
                    chunk=self.chunks[chunk_idx],
                    score=float(scores[int(local_idx)]),
                    rank=rank,
                )
            )
        return results


def export_bundled_index(
    output_path: Path,
    filing: FilingMetadata,
    chunks: list[DocumentChunk],
    *,
    embedding_model: str,
    embedding_dimensions: int | None = None,
    embeddings: list[list[float]] | None = None,
    index_version: str | None = None,
) -> RAGIndexDocument:
    """Export chunks and optional precomputed embeddings to an immutable JSON bundle."""
    if embeddings is not None and len(embeddings) != len(chunks):
        raise ValueError("Length of embeddings must match length of chunks.")

    version = index_version or f"{filing.ticker}-{filing.fiscal_year}-{filing.document_hash[:8]}"
    has_embeddings = bool(embeddings and len(embeddings) == len(chunks))
    dims = embedding_dimensions
    if dims is None and has_embeddings and embeddings:
        dims = len(embeddings[0])

    doc = RAGIndexDocument(
        index_version=version,
        created_at=datetime.now(timezone.utc).isoformat(),
        embedding_model=embedding_model,
        embedding_dimensions=dims,
        embeddings_present=has_embeddings,
        filing=filing,
        chunks=chunks,
        embeddings=embeddings or [],
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(doc.model_dump_json(indent=2), encoding="utf-8")
    return doc


class ChromaLocalVectorStore:
    """Persistent ChromaDB store for local ingestion and development.

    Requires optional dependency `chromadb`. Never used inside Vercel serverless functions.
    """

    backend_name = "chromadb-local"

    def __init__(
        self,
        persist_dir: Path,
        *,
        collection_name: str = "finquant_filings",
        embedding_model: str = "gemini-embedding-001",
    ):
        try:
            import chromadb
        except ImportError as exc:
            raise RuntimeError(
                "Local ChromaDB persistence requires optional dependency 'chromadb'. "
                "Install with: uv sync --group rag"
            ) from exc

        self.persist_dir = persist_dir
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(self.persist_dir))
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        self.embedding_model = embedding_model
        self.embedding_dimensions: int | None = None
        self.index_version: str | None = collection_name

    @property
    def embeddings_ready(self) -> bool:
        return self.collection.count() > 0

    def existing_chunk_ids(self, ids: list[str]) -> set[str]:
        if not ids:
            return set()
        found = self.collection.get(ids=ids, include=[])
        return set(found.get("ids") or [])

    def upsert_chunks(
        self,
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
    ) -> int:
        """Upsert only new or missing chunks to avoid unnecessary re-embedding."""
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have equal length.")
        if not chunks:
            return 0
        self.collection.upsert(
            ids=[c.chunk_id for c in chunks],
            embeddings=embeddings,
            documents=[c.text for c in chunks],
            metadatas=[
                {
                    "ticker": c.ticker,
                    "company": c.company,
                    "document_type": c.document_type,
                    "fiscal_year": c.fiscal_year,
                    "filing_date": c.filing_date,
                    "document_title": c.document_title,
                    "section": c.section,
                    "source_url": c.source_url,
                    "page": c.page if c.page is not None else -1,
                    "document_hash": c.document_hash,
                    "chunk_index": c.chunk_index,
                    "token_estimate": c.token_estimate,
                    "is_table": c.is_table,
                }
                for c in chunks
            ],
        )
        self.embedding_dimensions = len(embeddings[0])
        return len(chunks)

    def available_tickers(self) -> list[str]:
        data = self.collection.get(include=["metadatas"])
        tickers = {
            str(m["ticker"]).upper() for m in (data.get("metadatas") or []) if m and "ticker" in m
        }
        return sorted(tickers)

    def query(
        self,
        query_vector: list[float],
        *,
        ticker: str,
        top_k: int = 5,
        fiscal_year: int | None = None,
        document_type: str | None = None,
    ) -> list[RetrievedChunk]:
        clauses: list[dict] = [{"ticker": {"$eq": ticker.strip().upper()}}]
        if fiscal_year is not None:
            clauses.append({"fiscal_year": {"$eq": fiscal_year}})
        if document_type is not None:
            clauses.append({"document_type": {"$eq": document_type.strip().upper()}})
        where: dict = clauses[0] if len(clauses) == 1 else {"$and": clauses}

        raw = self.collection.query(
            query_embeddings=[query_vector],
            n_results=max(1, top_k),
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        ids = (raw.get("ids") or [[]])[0]
        docs = (raw.get("documents") or [[]])[0]
        metas = (raw.get("metadatas") or [[]])[0]
        dists = (raw.get("distances") or [[]])[0]

        results: list[RetrievedChunk] = []
        for rank, (cid, text, meta, dist) in enumerate(zip(ids, docs, metas, dists), start=1):
            page_val = meta.get("page")
            chunk = DocumentChunk(
                chunk_id=cid,
                ticker=str(meta["ticker"]),
                company=str(meta["company"]),
                document_type=str(meta["document_type"]),
                fiscal_year=int(meta["fiscal_year"]),
                filing_date=str(meta["filing_date"]),
                document_title=str(meta["document_title"]),
                section=str(meta["section"]),
                source_url=str(meta["source_url"]),
                page=None if page_val in (None, -1) else int(page_val),
                document_hash=str(meta["document_hash"]),
                chunk_index=int(meta["chunk_index"]),
                token_estimate=int(meta["token_estimate"]),
                is_table=bool(meta.get("is_table", False)),
                text=text,
            )
            cosine_sim = max(-1.0, min(1.0, 1.0 - float(dist)))
            results.append(RetrievedChunk(chunk=chunk, score=cosine_sim, rank=rank))
        return results
