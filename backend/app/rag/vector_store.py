"""Read-only local JSON filing chunk store (zero external vector DB or embeddings)."""

import json
from datetime import datetime, timezone
from pathlib import Path

from app.rag.schemas import DocumentChunk, FilingMetadata, RAGIndexDocument


class FilingChunkStore:
    """Loads an immutable, bundled JSON filing chunk index for local & Vercel serverless use."""

    backend_name = "local-lexical-index"

    def __init__(self, index_path: Path):
        self.index_path = index_path
        self.index_version: str | None = None
        self.chunks: list[DocumentChunk] = []
        self._load()

    def _load(self) -> None:
        if not self.index_path.exists():
            return
        raw = json.loads(self.index_path.read_text(encoding="utf-8"))
        # Backward-compatible validation (ignores legacy embedding fields cleanly)
        doc = RAGIndexDocument.model_validate(
            {
                "schema_version": raw.get("schema_version", "2.0"),
                "index_version": raw["index_version"],
                "created_at": raw["created_at"],
                "filing": raw["filing"],
                "chunks": raw["chunks"],
            }
        )
        self.index_version = doc.index_version
        self.chunks = doc.chunks

    @property
    def ready(self) -> bool:
        return len(self.chunks) > 0

    def available_tickers(self) -> list[str]:
        return sorted({c.ticker.upper() for c in self.chunks})

    def filter_chunks(
        self,
        *,
        ticker: str,
        fiscal_year: int | None = None,
        document_type: str | None = None,
    ) -> list[DocumentChunk]:
        """Return chunks strictly matching ticker and optional metadata filters."""
        target_ticker = ticker.strip().upper()
        target_doc = document_type.strip().upper() if document_type else None
        return [
            chunk
            for chunk in self.chunks
            if chunk.ticker == target_ticker
            and (fiscal_year is None or chunk.fiscal_year == fiscal_year)
            and (target_doc is None or chunk.document_type.upper() == target_doc)
        ]

    def has_documents(
        self,
        ticker: str,
        *,
        fiscal_year: int | None = None,
        document_type: str | None = None,
    ) -> bool:
        return bool(
            self.filter_chunks(
                ticker=ticker,
                fiscal_year=fiscal_year,
                document_type=document_type,
            )
        )


def export_chunk_index(
    output_path: Path,
    filing: FilingMetadata,
    chunks: list[DocumentChunk],
    *,
    index_version: str | None = None,
) -> RAGIndexDocument:
    """Export filing metadata and chunks to an immutable, zero-cost JSON bundle."""
    version = index_version or f"{filing.ticker}-{filing.fiscal_year}-{filing.document_hash[:8]}"
    doc = RAGIndexDocument(
        schema_version="2.0",
        index_version=version,
        created_at=datetime.now(timezone.utc).isoformat(),
        filing=filing,
        chunks=chunks,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(doc.model_dump_json(indent=2), encoding="utf-8")
    return doc
