"""CLI to ingest an official SEC filing into FinQuant AI's RAG index.

Examples:
    uv run python backend/scripts/ingest_filing.py \
        --input data/filings/aapl-20260926.htm \
        --ticker AAPL \
        --company "Apple Inc." \
        --cik 0000320193 \
        --fiscal-year 2026 \
        --filing-date 2026-11-03 \
        --period-end 2026-09-26 \
        --accession-number 0000320193-26-000026 \
        --source-url https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/aapl-20260926.htm \
        --document-title "Apple Inc. Form 10-K (FY2026)" \
        --max-chunks 50 \
        --embed \
        --chroma
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import settings  # noqa: E402
from app.rag.chunker import chunk_sections  # noqa: E402
from app.rag.embeddings import GeminiEmbedder  # noqa: E402
from app.rag.loader import is_priority_section, load_filing  # noqa: E402
from app.rag.schemas import DocumentChunk  # noqa: E402
from app.rag.vector_store import ChromaLocalVectorStore, export_bundled_index  # noqa: E402


def _select_diverse_chunks(chunks: list[DocumentChunk], max_chunks: int) -> list[DocumentChunk]:
    """Select up to max_chunks prioritizing key 10-K sections across Business, Risk, and MD&A."""
    if max_chunks <= 0 or len(chunks) <= max_chunks:
        return chunks

    priority = [c for c in chunks if is_priority_section(c.section)]
    pool = priority if len(priority) >= min(15, max_chunks) else chunks

    # Group by normalized section so we get balanced coverage across Item 1, 1A, 7, etc.
    by_section: dict[str, list[DocumentChunk]] = {}
    for c in pool:
        key = c.section.lower().split("—")[0].strip()[:30]
        by_section.setdefault(key, []).append(c)

    selected: list[DocumentChunk] = []
    round_idx = 0
    while len(selected) < max_chunks:
        added = False
        for sec_chunks in by_section.values():
            if round_idx < len(sec_chunks):
                selected.append(sec_chunks[round_idx])
                added = True
                if len(selected) >= max_chunks:
                    break
        if not added:
            break
        round_idx += 1

    # Restore reading order
    selected.sort(key=lambda c: c.chunk_index)
    return selected


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest an official SEC filing for FinQuant RAG.")
    parser.add_argument("--input", required=True, type=Path, help="Path to HTML or PDF filing.")
    parser.add_argument("--ticker", required=True, help="Ticker symbol (e.g., AAPL).")
    parser.add_argument("--company", required=True, help="Company legal name.")
    parser.add_argument("--cik", default=None, help="SEC CIK identifier.")
    parser.add_argument("--document-type", default="10-K", help="Filing type (default: 10-K).")
    parser.add_argument("--fiscal-year", required=True, type=int, help="Fiscal year integer.")
    parser.add_argument("--filing-date", required=True, help="SEC filing date (YYYY-MM-DD).")
    parser.add_argument("--period-end", default=None, help="Period end date (YYYY-MM-DD).")
    parser.add_argument("--accession-number", default=None, help="SEC accession number.")
    parser.add_argument("--source-url", required=True, help="Official SEC filing URL.")
    parser.add_argument("--document-title", required=True, help="Human-readable document title.")
    parser.add_argument("--chunk-size", type=int, default=400, help="Target tokens per chunk.")
    parser.add_argument("--chunk-overlap", type=int, default=60, help="Overlap tokens.")
    parser.add_argument(
        "--max-chunks",
        type=int,
        default=50,
        help="Maximum chunks to include in the compact Vercel bundle (0 = all).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=settings.rag_index_path,
        help="Output path for bundled JSON vector index.",
    )
    parser.add_argument(
        "--embed",
        action="store_true",
        help="Generate Gemini embeddings (requires GEMINI_API_KEY).",
    )
    parser.add_argument(
        "--chroma",
        action="store_true",
        help="Persist chunks and embeddings to local ChromaDB (requires optional chromadb).",
    )
    args = parser.parse_args()

    if not args.input.exists():
        raise SystemExit(f"Input file not found: {args.input}")

    metadata = {
        "ticker": args.ticker,
        "company": args.company,
        "cik": args.cik,
        "document_type": args.document_type,
        "fiscal_year": args.fiscal_year,
        "filing_date": args.filing_date,
        "period_end": args.period_end,
        "accession_number": args.accession_number,
        "source_url": args.source_url,
        "document_title": args.document_title,
    }

    filing, sections = load_filing(args.input, metadata)
    all_chunks = chunk_sections(
        filing,
        sections,
        chunk_size_tokens=args.chunk_size,
        chunk_overlap_tokens=args.chunk_overlap,
    )
    selected = _select_diverse_chunks(all_chunks, args.max_chunks)

    embeddings: list[list[float]] | None = None
    embedding_dims: int | None = None
    if args.embed:
        embedder = GeminiEmbedder(settings)
        if not embedder.configured:
            raise SystemExit(
                "GEMINI_API_KEY is not set. Export GEMINI_API_KEY to run with --embed, "
                "or omit --embed to export chunks only."
            )
        embeddings = embedder.embed_documents(
            [c.text for c in selected],
            titles=[f"{c.document_title} — {c.section}" for c in selected],
        )
        embedding_dims = len(embeddings[0]) if embeddings else None

    if args.chroma:
        if embeddings is None:
            raise SystemExit("--chroma requires --embed so real Gemini vectors are stored.")
        chroma = ChromaLocalVectorStore(
            settings.rag_chroma_dir,
            embedding_model=settings.gemini_embedding_model,
        )
        existing = chroma.existing_chunk_ids([c.chunk_id for c in selected])
        new_pairs = [(c, v) for c, v in zip(selected, embeddings) if c.chunk_id not in existing]
        if new_pairs:
            chroma.upsert_chunks([p[0] for p in new_pairs], [p[1] for p in new_pairs])

    doc = export_bundled_index(
        args.output,
        filing,
        selected,
        embedding_model=settings.gemini_embedding_model,
        embedding_dimensions=embedding_dims,
        embeddings=embeddings,
    )

    section_counts: dict[str, int] = {}
    for c in selected:
        section_counts[c.section] = section_counts.get(c.section, 0) + 1

    print(
        json.dumps(
            {
                "status": "ok",
                "ticker": filing.ticker,
                "fiscal_year": filing.fiscal_year,
                "filing_date": filing.filing_date,
                "document_hash": filing.document_hash,
                "sections_extracted": len(sections),
                "total_chunks_generated": len(all_chunks),
                "chunks_bundled": len(selected),
                "embeddings_present": doc.embeddings_present,
                "embedding_model": doc.embedding_model,
                "embedding_dimensions": doc.embedding_dimensions,
                "output_path": str(args.output),
                "output_bytes": args.output.stat().st_size,
                "bundled_sections": section_counts,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
