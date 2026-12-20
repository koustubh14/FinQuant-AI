"""Persistent local FAISS + sentence-transformers dense retrieval store (CPU-first).

Designed for ₹0 recurring inference cost on consumer laptops (Windows 11, 16 GB RAM, CPU/Iris Xe).
Default embedding model: `BAAI/bge-small-en-v1.5` (384-dim, ~133 MB).
Configurable to `BAAI/bge-m3` on systems with more RAM/compute.
"""

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from app.rag.schemas import DocumentChunk

# BGE retrieval instruction prefix for asymmetric query encoding
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def _query_prefix_for_model(model_name: str) -> str:
    lower = model_name.lower()
    if "bge-" in lower and "m3" not in lower:
        return BGE_QUERY_PREFIX
    return ""


class FaissDenseStore:
    """Persists and reloads a FAISS IndexFlatIP index with full model/version metadata."""

    def __init__(
        self,
        index_dir: Path,
        *,
        model_name: str = "BAAI/bge-small-en-v1.5",
        device: str = "cpu",
    ):
        self.index_dir = Path(index_dir)
        self.index_file = self.index_dir / "index.faiss"
        self.manifest_file = self.index_dir / "manifest.json"
        self.model_name = model_name
        self.device = device
        self.query_prefix = _query_prefix_for_model(model_name)
        self._encoder: Any = None
        self._faiss: Any = None
        self._index: Any = None
        self.manifest: dict[str, Any] | None = None
        self.model_load_ms: float = 0.0
        self._id_to_pos: dict[str, int] = {}

    @property
    def dependencies_available(self) -> bool:
        try:
            import faiss  # noqa: F401
            import sentence_transformers  # noqa: F401

            return True
        except ImportError:
            return False

    @property
    def index_loaded(self) -> bool:
        return self._index is not None and self.manifest is not None

    def _load_faiss(self):
        if self._faiss is None:
            import faiss

            self._faiss = faiss
        return self._faiss

    def _load_encoder(self):
        if self._encoder is None:
            from sentence_transformers import SentenceTransformer

            t0 = time.perf_counter()
            self._encoder = SentenceTransformer(self.model_name, device=self.device)
            self.model_load_ms = round((time.perf_counter() - t0) * 1000, 2)
        return self._encoder

    def build_and_save(
        self,
        chunks: list[DocumentChunk],
        *,
        index_version: str,
    ) -> dict[str, Any]:
        """Encode chunks on CPU, build normalized FAISS IndexFlatIP, and persist to disk."""
        if not chunks:
            raise ValueError("Cannot build FAISS index from empty chunk list.")
        faiss = self._load_faiss()
        encoder = self._load_encoder()

        texts = [f"{c.section}\n{c.text}" for c in chunks]
        t0 = time.perf_counter()
        vectors = encoder.encode(
            texts,
            batch_size=16,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        encode_ms = round((time.perf_counter() - t0) * 1000, 2)
        arr = np.asarray(vectors, dtype=np.float32)
        if not np.all(np.isfinite(arr)):
            raise ValueError("Generated embeddings contain non-finite values.")

        dim = int(arr.shape[1])
        index = faiss.IndexFlatIP(dim)
        index.add(arr)

        self.index_dir.mkdir(parents=True, exist_ok=True)
        faiss.write_index(index, str(self.index_file))

        chunk_ids = [c.chunk_id for c in chunks]
        manifest: dict[str, Any] = {
            "schema_version": "1.0",
            "index_version": index_version,
            "model_name": self.model_name,
            "device": self.device,
            "query_prefix": self.query_prefix,
            "normalize_embeddings": True,
            "metric": "cosine_via_inner_product",
            "dimensions": dim,
            "chunk_count": len(chunks),
            "encode_ms": encode_ms,
            "model_load_ms": self.model_load_ms,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "chunk_ids": chunk_ids,
            "chunk_metadata": [
                {
                    "chunk_id": c.chunk_id,
                    "ticker": c.ticker,
                    "fiscal_year": c.fiscal_year,
                    "document_type": c.document_type,
                    "document_hash": c.document_hash,
                    "section": c.section,
                }
                for c in chunks
            ],
        }
        self.manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        self._index = index
        self.manifest = manifest
        self._id_to_pos = {cid: pos for pos, cid in enumerate(chunk_ids)}
        return manifest

    def load(self) -> bool:
        """Load persisted FAISS index and manifest from disk; returns False if missing."""
        if self.index_loaded:
            return True
        if not self.index_file.exists() or not self.manifest_file.exists():
            return False
        try:
            faiss = self._load_faiss()
            manifest = json.loads(self.manifest_file.read_text(encoding="utf-8"))
            index = faiss.read_index(str(self.index_file))
            chunk_ids = list(manifest.get("chunk_ids") or [])
            if index.ntotal != len(chunk_ids):
                return False
            self.manifest = manifest
            self.model_name = str(manifest.get("model_name") or self.model_name)
            self.query_prefix = str(
                manifest.get("query_prefix", _query_prefix_for_model(self.model_name))
            )
            self._index = index
            self._id_to_pos = {cid: pos for pos, cid in enumerate(chunk_ids)}
            return True
        except Exception:
            return False

    def encode_query(self, question: str) -> tuple[np.ndarray, float]:
        """Encode a query with consistent prefix and L2 normalization."""
        encoder = self._load_encoder()
        t0 = time.perf_counter()
        text = f"{self.query_prefix}{question.strip()}"
        vec = encoder.encode([text], normalize_embeddings=True, show_progress_bar=False)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return np.asarray(vec, dtype=np.float32), elapsed_ms

    def score_candidates(
        self,
        question: str,
        candidate_chunk_ids: list[str],
    ) -> tuple[dict[str, float], float] | None:
        """Compute exact cosine scores strictly within metadata-filtered candidate_chunk_ids."""
        if not candidate_chunk_ids or not self.load() or self._index is None:
            return None
        positions = [
            (cid, self._id_to_pos[cid]) for cid in candidate_chunk_ids if cid in self._id_to_pos
        ]
        if not positions:
            return None
        try:
            q_vec, elapsed_ms = self.encode_query(question)
            if q_vec.shape[1] != self._index.d:
                return None
            # Reconstruct strictly pre-filtered vectors so zero cross-company/FY leakage occurs
            mat = np.vstack([self._index.reconstruct(pos) for _, pos in positions])
            sims = (mat @ q_vec[0]).astype(float)
            scores = {cid: max(0.0, float(sim)) for (cid, _), sim in zip(positions, sims)}
            return scores, elapsed_ms
        except Exception:
            return None
