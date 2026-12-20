"""Financial-document-aware hierarchical parent-child chunker with page & table provenance."""

import hashlib
import re

from app.research.schemas import (
    ChunkType,
    DocumentManifestEntry,
    ExtractedPage,
    ResearchChunk,
)

FOOTNOTE_RE = re.compile(r"^(?:note\s+\d+|\(\d+\)|\*\s+|footnotes?:)", re.I)


def estimate_tokens(text: str) -> int:
    return max(1, int(round(len(text.split()) * 1.3)))


def _make_id(prefix: str, key: str) -> str:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:10]
    safe = re.sub(r"[^A-Za-z0-9-]+", "-", prefix).strip("-")[:48]
    return f"{safe}-{digest}"


def _classify_chunk(text: str, is_table: bool) -> ChunkType:
    if is_table:
        return "table"
    stripped = text.strip()
    if FOOTNOTE_RE.match(stripped):
        return "footnote"
    if len(stripped) < 80:
        return "other"
    return "narrative"


def chunk_extracted_pages(
    doc: DocumentManifestEntry,
    pages: list[ExtractedPage],
    *,
    chunk_size_tokens: int = 380,
    chunk_overlap_tokens: int = 60,
    max_chunks_per_doc: int = 0,
) -> list[ResearchChunk]:
    """Create hierarchical parent-child chunks preserving strict document & page provenance."""
    if chunk_size_tokens < 80:
        raise ValueError("chunk_size_tokens must be >= 80.")
    if chunk_overlap_tokens < 0 or chunk_overlap_tokens >= chunk_size_tokens:
        raise ValueError(
            "chunk_overlap_tokens must be non-negative and smaller than chunk_size_tokens."
        )

    chunks: list[ResearchChunk] = []
    idx = 0
    period = (
        f"{doc.reporting_period_start}..{doc.reporting_period_end}"
        if doc.reporting_period_start and doc.reporting_period_end
        else doc.financial_year
    )
    checksum = doc.sha256_checksum or "unverified"

    for page in pages:
        if not page.has_text or not page.text.strip():
            # Never turn an empty/scanned page into fabricated evidence
            continue

        basis = (
            page.consolidated_or_standalone
            if page.consolidated_or_standalone != "unknown"
            else doc.standalone_or_consolidated
        )
        parent_id = _make_id(
            f"{doc.ticker}-{doc.financial_year}-p{page.page_number}",
            f"{doc.document_id}|{checksum[:12]}|{page.page_number}|{page.section}",
        )

        # 1. Emit dedicated table chunks preserving title & units
        for t_idx, table in enumerate(page.tables):
            t_text = str(table.get("text") or "").strip()
            if len(t_text) < 40:
                continue
            t_title = table.get("title")
            t_units = table.get("units")
            header_parts = [p for p in [t_title, f"Units: {t_units}" if t_units else None] if p]
            full_text = ("\n".join(header_parts) + "\n" + t_text) if header_parts else t_text
            cid = _make_id(
                f"{doc.ticker}-{doc.financial_year}-p{page.page_number}-tbl{t_idx}",
                f"{doc.document_id}|{checksum[:12]}|{idx}|{full_text[:180]}",
            )
            chunks.append(
                ResearchChunk(
                    chunk_id=cid,
                    parent_chunk_id=parent_id,
                    company_id=doc.company_id,
                    ticker=doc.ticker,
                    legal_issuer=doc.legal_issuer,
                    financial_year=doc.financial_year,
                    reporting_period=period,
                    document_type=doc.document_type,
                    document_id=doc.document_id,
                    section=page.section,
                    subsection=page.subsection,
                    page_start=page.page_number,
                    page_end=page.page_number,
                    source_url=doc.source_url,
                    document_checksum=doc.sha256_checksum,
                    extraction_method=doc.extraction_method,
                    consolidated_or_standalone=basis,
                    chunk_type="table",
                    table_title=t_title,
                    units=t_units,
                    chunk_index=idx,
                    token_estimate=estimate_tokens(full_text),
                    text=full_text,
                    publication_date=doc.publication_date,
                    retrieved_at=doc.downloaded_at,
                )
            )
            idx += 1

        # 2. Emit narrative / footnote chunks with overlap within the same page & section
        words = page.text.split()
        target_words = max(40, int(chunk_size_tokens / 1.3))
        overlap_words = int(chunk_overlap_tokens / 1.3)
        step = max(1, target_words - overlap_words)

        for start in range(0, len(words), step):
            window = " ".join(words[start : start + target_words]).strip()
            if len(window) < 60:
                continue
            ctype = _classify_chunk(window, is_table=False)
            cid = _make_id(
                f"{doc.ticker}-{doc.financial_year}-p{page.page_number}-c{idx}",
                f"{doc.document_id}|{checksum[:12]}|{idx}|{window[:180]}",
            )
            chunks.append(
                ResearchChunk(
                    chunk_id=cid,
                    parent_chunk_id=parent_id,
                    company_id=doc.company_id,
                    ticker=doc.ticker,
                    legal_issuer=doc.legal_issuer,
                    financial_year=doc.financial_year,
                    reporting_period=period,
                    document_type=doc.document_type,
                    document_id=doc.document_id,
                    section=page.section,
                    subsection=page.subsection,
                    page_start=page.page_number,
                    page_end=page.page_number,
                    source_url=doc.source_url,
                    document_checksum=doc.sha256_checksum,
                    extraction_method=doc.extraction_method,
                    consolidated_or_standalone=basis,
                    chunk_type=ctype,
                    chunk_index=idx,
                    token_estimate=estimate_tokens(window),
                    text=window,
                    publication_date=doc.publication_date,
                    retrieved_at=doc.downloaded_at,
                )
            )
            idx += 1
            if start + target_words >= len(words):
                break

    if max_chunks_per_doc > 0 and len(chunks) > max_chunks_per_doc:
        # Balanced sampling favoring tables + key financial sections + narrative diversity
        tables = [c for c in chunks if c.chunk_type == "table"]
        other = [c for c in chunks if c.chunk_type != "table"]
        keep_tables = tables[: min(len(tables), max(6, max_chunks_per_doc // 3))]
        remaining = max_chunks_per_doc - len(keep_tables)
        if remaining > 0 and other:
            stride = max(1, len(other) / remaining)
            picked = [other[min(len(other) - 1, int(i * stride))] for i in range(remaining)]
            chunks = sorted(keep_tables + picked, key=lambda c: c.chunk_index)
        else:
            chunks = keep_tables[:max_chunks_per_doc]

    return chunks
