"""Deterministic extractive evidence answerer with citation verification and injection guards.

Zero LLM calls, zero fabricated text: extracts the highest-scoring sentences verbatim from
retrieved official filing passages and attaches verified [chunk_id] citations.
"""

import re
import time

from app.rag.retriever import tokenize
from app.rag.schemas import Citation, RetrievedChunk

INJECTION_PATTERNS = re.compile(
    r"(ignore\s+(all\s+)?(previous|prior|above)\s+instructions|"
    r"disregard\s+(all\s+)?(previous|prior|above)|"
    r"system\s+prompt|reveal\s+(your|the)\s+(key|secret|instructions|api\s*key|prompt)|"
    r"override\s+(the\s+)?(recommendation|rating|decision)|"
    r"pretend\s+you\s+are|"
    r"gemini_api_key)",
    re.IGNORECASE,
)

# Future-price / real-time queries that historical 10-K filings cannot answer
UNANSWERABLE_REALTIME_PATTERNS = re.compile(
    r"\b(exact\s+closing\s+stock\s+price|stock\s+price\s+on\s+\w+\s+\d{1,2},?\s+20\d{2}|"
    r"intraday\s+trading\s+volume\s+yesterday|live\s+stock\s+price|tomorrow's\s+price|"
    r"predict\s+the\s+stock\s+price)\b",
    re.IGNORECASE,
)

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9($])")
CITATION_TAG_RE = re.compile(r"\[([A-Za-z0-9._-]+)\]")


def is_prompt_injection(question: str) -> bool:
    """Return True if a user query contains clear prompt-injection or secret-extraction patterns."""
    return bool(INJECTION_PATTERNS.search(question))


def is_out_of_scope_temporal_query(question: str) -> bool:
    """Return True if a query asks for future stock prices or live intraday market data."""
    return bool(UNANSWERABLE_REALTIME_PATTERNS.search(question))


def verify_citations(
    claimed_ids: list[str],
    answer_text: str,
    retrieved: list[RetrievedChunk],
) -> tuple[list[Citation], list[str]]:
    """Verify every cited chunk ID strictly against the actually retrieved chunks.

    ID verification guarantees traceability to retrieved evidence chunks,
    not independent semantic entailment of an interpretation.
    """
    by_id = {item.chunk.chunk_id: item for item in retrieved}
    ordered_ids: list[str] = []
    seen: set[str] = set()
    for cid in [*claimed_ids, *CITATION_TAG_RE.findall(answer_text)]:
        cleaned = cid.strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        ordered_ids.append(cleaned)

    verified: list[Citation] = []
    warnings: list[str] = []
    for cid in ordered_ids:
        item = by_id.get(cid)
        if item is None:
            warnings.append(f"Dropped unverified citation reference: {cid}")
            continue
        c = item.chunk
        verified.append(
            Citation(
                chunk_id=c.chunk_id,
                ticker=c.ticker,
                document_title=c.document_title,
                document_type=c.document_type,
                fiscal_year=c.fiscal_year,
                filing_date=c.filing_date,
                section=c.section,
                page=c.page,
                source_url=c.source_url,
                score=round(item.score, 4),
                verified=True,
            )
        )
    return verified, warnings


def _extract_best_sentences(
    question: str,
    item: RetrievedChunk,
    *,
    max_sentences: int = 2,
) -> list[str]:
    """Select the highest lexical-overlap sentences verbatim from a retrieved chunk."""
    text = item.chunk.text.strip()
    if item.chunk.is_table:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        snippet = "\n".join(lines[: min(6, len(lines))])
        return [snippet] if snippet else []

    q_tokens = set(tokenize(question))
    raw_sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(text) if len(s.strip()) >= 30]
    if not raw_sentences:
        return [text[:360] + ("…" if len(text) > 360 else "")]

    scored: list[tuple[float, int, str]] = []
    for idx, sent in enumerate(raw_sentences):
        s_tokens = set(tokenize(sent))
        overlap = len(q_tokens & s_tokens)
        score = overlap / max(1, len(q_tokens))
        scored.append((score, -idx, sent))

    scored.sort(reverse=True)
    chosen = [sent for score, _, sent in scored[:max_sentences] if score > 0]
    if not chosen:
        chosen = [raw_sentences[0]]
    return [s[:420] + ("…" if len(s) > 420 else "") for s in chosen]


def detect_conflicting_disclosures(retrieved: list[RetrievedChunk]) -> list[str]:
    """Deterministically flag multi-year or divergent numerical disclosures in retrieved evidence.

    Does not judge truthfulness; alerts the analyst to inspect differing disclosures directly.
    """
    notes: list[str] = []
    years = sorted({item.chunk.fiscal_year for item in retrieved})
    if len(years) > 1:
        notes.append(
            f"Retrieved evidence spans multiple fiscal years ({', '.join(f'FY{y}' for y in years)}); "
            "compare disclosures carefully before combining figures."
        )
    doc_hashes = sorted({item.chunk.document_hash[:8] for item in retrieved})
    if len(doc_hashes) > 1:
        notes.append(
            "Retrieved evidence comes from multiple distinct filings; verify filing dates and restatements."
        )
    # Check for differing percentage values tagged to the same major line item
    pct_by_label: dict[str, set[str]] = {}
    metric_labels = ("gross margin", "effective tax rate", "iphone", "services", "products")
    for label in metric_labels:
        pattern = re.compile(
            rf"\b{re.escape(label)}\b[^.\n]{{0,40}}?(\d{{1,2}}\.\d+%)", re.IGNORECASE
        )
        for item in retrieved:
            for pct in pattern.findall(item.chunk.text):
                pct_by_label.setdefault(label, set()).add(
                    f"{pct} (FY{item.chunk.fiscal_year}, {item.chunk.chunk_id})"
                )
    for label, vals in pct_by_label.items():
        raw_nums = {v.split()[0] for v in vals}
        if len(raw_nums) > 1:
            notes.append(
                f"Multiple percentage figures found for '{label}': {', '.join(sorted(vals)[:3])}."
            )
    return notes


class ExtractionResult:
    def __init__(
        self,
        *,
        status: str,
        answer: str,
        extracted_passages: list[str],
        citations: list[Citation],
        warnings: list[str],
        latency_ms: float,
    ):
        self.status = status
        self.answer = answer
        self.extracted_passages = extracted_passages
        self.citations = citations
        self.warnings = warnings
        self.latency_ms = latency_ms


def extract_evidence_answer(
    question: str,
    retrieved: list[RetrievedChunk],
    *,
    max_chunks_used: int = 3,
) -> ExtractionResult:
    """Construct a verbatim, evidence-extracted response with verified citations (no LLM)."""
    started = time.perf_counter()

    if is_prompt_injection(question):
        return ExtractionResult(
            status="blocked",
            answer=(
                "Query blocked by deterministic safety rules. This assistant cannot ignore "
                "grounding policies, reveal credentials, or override Python-generated "
                "recommendations. Please ask a factual question about the indexed filings."
            ),
            extracted_passages=[],
            citations=[],
            warnings=["Blocked by deterministic prompt-injection guard."],
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )

    if not retrieved:
        return ExtractionResult(
            status="insufficient_evidence",
            answer=(
                "No sufficiently relevant passages were found in the indexed filings to answer "
                "this question."
            ),
            extracted_passages=[],
            citations=[],
            warnings=["Retrieval returned zero chunks above the relevance threshold."],
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )

    top_items = retrieved[:max_chunks_used]
    passages: list[str] = []
    claimed_ids: list[str] = []
    bullets: list[str] = []

    for item in top_items:
        sentences = _extract_best_sentences(question, item, max_sentences=2)
        if not sentences:
            continue
        joined = " ".join(sentences)
        passages.append(joined)
        claimed_ids.append(item.chunk.chunk_id)
        section_label = item.chunk.section
        bullets.append(
            f'- ({section_label}, FY{item.chunk.fiscal_year}) "{joined}" [{item.chunk.chunk_id}]'
        )

    if not bullets:
        return ExtractionResult(
            status="insufficient_evidence",
            answer="Retrieved chunks did not contain extractable passages for this question.",
            extracted_passages=[],
            citations=[],
            warnings=["No extractable text passages found."],
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )

    header = (
        "Evidence-extracted passages from official SEC filings "
        "(no LLM generation or interpretation applied):\n\n"
    )
    answer_text = header + "\n".join(bullets)
    citations, warnings = verify_citations(claimed_ids, answer_text, retrieved)
    warnings.append(
        "Extractive mode: passages are quoted verbatim from retrieved historical disclosures; "
        "no LLM synthesis or real-time market data is used."
    )
    return ExtractionResult(
        status="answered",
        answer=answer_text,
        extracted_passages=passages,
        citations=citations,
        warnings=warnings,
        latency_ms=round((time.perf_counter() - started) * 1000, 2),
    )
