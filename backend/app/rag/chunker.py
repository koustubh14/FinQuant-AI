"""Semantic section-aware chunker with stable IDs and table preservation."""

import hashlib
import re

from app.rag.schemas import DocumentChunk, DocumentSection, FilingMetadata

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def estimate_tokens(text: str) -> int:
    """Fast, deterministic token estimate (~1.3 tokens per whitespace-delimited word)."""
    words = len(text.split())
    return max(1, int(round(words * 1.3)))


def make_chunk_id(
    ticker: str,
    document_type: str,
    fiscal_year: int,
    document_hash: str,
    section_id: str,
    chunk_index: int,
    text: str,
) -> str:
    """Generate a deterministic, content-addressed chunk ID."""
    payload = f"{ticker.upper()}|{document_type}|{fiscal_year}|{document_hash[:12]}|{section_id}|{chunk_index}|{text[:200]}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:10]
    safe_section = re.sub(r"[^a-z0-9]+", "-", section_id.lower()).strip("-")[:24] or "sec"
    return (
        f"{ticker.upper()}-{fiscal_year}-{document_type}-{safe_section}-{chunk_index:03d}-{digest}"
    )


def _split_long_paragraph(paragraph: str, max_tokens: int) -> list[str]:
    """Split a paragraph longer than max_tokens along sentence boundaries."""
    if estimate_tokens(paragraph) <= max_tokens:
        return [paragraph]
    sentences = SENTENCE_SPLIT_RE.split(paragraph)
    units: list[str] = []
    current: list[str] = []
    current_tokens = 0
    for sentence in sentences:
        s_tokens = estimate_tokens(sentence)
        if current and current_tokens + s_tokens > max_tokens:
            units.append(" ".join(current).strip())
            current = [sentence]
            current_tokens = s_tokens
        else:
            current.append(sentence)
            current_tokens += s_tokens
    if current:
        units.append(" ".join(current).strip())
    return [u for u in units if u]


def _overlap_tail(paragraphs: list[str], overlap_tokens: int) -> list[str]:
    """Retain trailing words/paragraphs up to overlap_tokens for context continuity."""
    if overlap_tokens <= 0 or not paragraphs:
        return []
    combined = " ".join(paragraphs).split()
    target_words = max(1, int(overlap_tokens / 1.3))
    if len(combined) <= target_words:
        return [" ".join(combined)]
    return [" ".join(combined[-target_words:])]


def chunk_sections(
    filing: FilingMetadata,
    sections: list[DocumentSection],
    *,
    chunk_size_tokens: int = 400,
    chunk_overlap_tokens: int = 60,
    max_table_tokens: int = 650,
    min_chunk_tokens: int = 40,
) -> list[DocumentChunk]:
    """Chunk filing sections while keeping tables intact and preserving provenance metadata."""
    if chunk_size_tokens < 100:
        raise ValueError("chunk_size_tokens must be at least 100.")
    if chunk_overlap_tokens < 0 or chunk_overlap_tokens >= chunk_size_tokens:
        raise ValueError(
            "chunk_overlap_tokens must be non-negative and smaller than chunk_size_tokens."
        )

    chunks: list[DocumentChunk] = []
    global_index = 0

    for section in sections:
        if section.is_table:
            table_tokens = estimate_tokens(section.text)
            if table_tokens < min_chunk_tokens:
                continue
            # Keep compact financial tables intact; split only if oversized by row boundaries
            if table_tokens <= max_table_tokens:
                blocks = [section.text]
            else:
                rows = [r for r in section.text.split("\n") if r.strip()]
                header = rows[0] if rows else ""
                blocks = []
                buf: list[str] = []
                buf_tokens = 0
                for row in rows[1:]:
                    r_tokens = estimate_tokens(row)
                    if buf and buf_tokens + r_tokens > chunk_size_tokens:
                        blocks.append("\n".join([header, *buf]).strip())
                        buf = [row]
                        buf_tokens = estimate_tokens(header) + r_tokens
                    else:
                        buf.append(row)
                        buf_tokens += r_tokens
                if buf:
                    blocks.append("\n".join([header, *buf]).strip())

            for block in blocks:
                cid = make_chunk_id(
                    filing.ticker,
                    filing.document_type,
                    filing.fiscal_year,
                    filing.document_hash,
                    section.section_id,
                    global_index,
                    block,
                )
                chunks.append(
                    DocumentChunk(
                        chunk_id=cid,
                        ticker=filing.ticker,
                        company=filing.company,
                        document_type=filing.document_type,
                        fiscal_year=filing.fiscal_year,
                        filing_date=filing.filing_date,
                        document_title=filing.document_title,
                        section=section.section_title,
                        source_url=filing.source_url,
                        page=section.page,
                        document_hash=filing.document_hash,
                        chunk_index=global_index,
                        token_estimate=estimate_tokens(block),
                        is_table=True,
                        text=block,
                    )
                )
                global_index += 1
            continue

        # Prose section chunking by paragraphs with sentence fallback and overlap
        raw_paragraphs = [p.strip() for p in section.text.split("\n\n") if p.strip()]
        units: list[str] = []
        for para in raw_paragraphs:
            units.extend(_split_long_paragraph(para, chunk_size_tokens))

        buffer: list[str] = []
        buffer_tokens = 0

        for unit in units:
            u_tokens = estimate_tokens(unit)
            if buffer and buffer_tokens + u_tokens > chunk_size_tokens:
                chunk_text = "\n\n".join(buffer).strip()
                if estimate_tokens(chunk_text) >= min_chunk_tokens:
                    cid = make_chunk_id(
                        filing.ticker,
                        filing.document_type,
                        filing.fiscal_year,
                        filing.document_hash,
                        section.section_id,
                        global_index,
                        chunk_text,
                    )
                    chunks.append(
                        DocumentChunk(
                            chunk_id=cid,
                            ticker=filing.ticker,
                            company=filing.company,
                            document_type=filing.document_type,
                            fiscal_year=filing.fiscal_year,
                            filing_date=filing.filing_date,
                            document_title=filing.document_title,
                            section=section.section_title,
                            source_url=filing.source_url,
                            page=section.page,
                            document_hash=filing.document_hash,
                            chunk_index=global_index,
                            token_estimate=estimate_tokens(chunk_text),
                            is_table=False,
                            text=chunk_text,
                        )
                    )
                    global_index += 1
                overlap = _overlap_tail(buffer, chunk_overlap_tokens)
                buffer = [*overlap, unit]
                buffer_tokens = sum(estimate_tokens(x) for x in buffer)
            else:
                buffer.append(unit)
                buffer_tokens += u_tokens

        if buffer:
            chunk_text = "\n\n".join(buffer).strip()
            if estimate_tokens(chunk_text) >= min_chunk_tokens:
                cid = make_chunk_id(
                    filing.ticker,
                    filing.document_type,
                    filing.fiscal_year,
                    filing.document_hash,
                    section.section_id,
                    global_index,
                    chunk_text,
                )
                chunks.append(
                    DocumentChunk(
                        chunk_id=cid,
                        ticker=filing.ticker,
                        company=filing.company,
                        document_type=filing.document_type,
                        fiscal_year=filing.fiscal_year,
                        filing_date=filing.filing_date,
                        document_title=filing.document_title,
                        section=section.section_title,
                        source_url=filing.source_url,
                        page=section.page,
                        document_hash=filing.document_hash,
                        chunk_index=global_index,
                        token_estimate=estimate_tokens(chunk_text),
                        is_table=False,
                        text=chunk_text,
                    )
                )
                global_index += 1

    return chunks
