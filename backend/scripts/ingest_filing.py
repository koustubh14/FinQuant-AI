"""CLI to ingest an official SEC filing into FinQuant AI's zero-cost RAG chunk index.

Example:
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
        --max-chunks 50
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
from app.rag.loader import is_priority_section, load_filing  # noqa: E402
from app.rag.schemas import DocumentChunk  # noqa: E402
from app.rag.vector_store import export_chunk_index  # noqa: E402


def _select_diverse_chunks(chunks: list[DocumentChunk], max_chunks: int) -> list[DocumentChunk]:
    """Select up to max_chunks prioritizing key 10-K sections across Business, Risk, and MD&A."""
    if max_chunks <= 0 or len(chunks) <= max_chunks:
        return chunks

    priority = [c for c in chunks if is_priority_section(c.section)]
    pool = priority if len(priority) >= min(15, max_chunks) else chunks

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
        help="Maximum chunks to include in the compact bundle (0 = all).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=settings.rag_index_path,
        help="Output path for bundled JSON chunk index.",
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
    doc = export_chunk_index(args.output, filing, selected)

    section_counts: dict[str, int] = {}
    for c in selected:
        section_counts[c.section] = section_counts.get(c.section, 0) + 1

    print(
        json.dumps(
            {
                "status": "ok",
                "schema_version": doc.schema_version,
                "ticker": filing.ticker,
                "fiscal_year": filing.fiscal_year,
                "filing_date": filing.filing_date,
                "document_hash": filing.document_hash,
                "sections_extracted": len(sections),
                "total_chunks_generated": len(all_chunks),
                "chunks_bundled": len(selected),
                "output_path": args.output.name,
                "output_bytes": args.output.stat().st_size,
                "bundled_sections": section_counts,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
