"""Document loader for SEC EDGAR HTML filings and PDF financial reports."""

import hashlib
import re
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from app.rag.schemas import DocumentSection, FilingMetadata

# Canonical SEC Form 10-K section patterns
ITEM_PATTERN = re.compile(
    r"^(ITEM\s+(?:1[AB]?|2|3|4|5|6|7A?|8|9[AB]?|10|11|12|13|14|15|16)\.?\s*[A-Za-z0-9,&\-/()'’\u2019\u2013\u2014\s]{0,110})$",
    re.IGNORECASE,
)

# High-value sections prioritized for compact RAG indexes
PRIORITY_ITEM_KEYWORDS = (
    "item 1.",
    "item 1 ",
    "item 1a.",
    "item 1a ",
    "item 1b.",
    "item 1b ",
    "item 1c.",
    "item 1c ",
    "item 7.",
    "item 7 ",
    "item 7a.",
    "item 7a ",
)

WHITESPACE_RE = re.compile(r"[ \t\u00a0]+")
MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def compute_document_hash(content: bytes) -> str:
    """Compute SHA-256 hash of raw source bytes for deduplication and provenance."""
    return hashlib.sha256(content).hexdigest()


def clean_text(text: str) -> str:
    """Normalize whitespace and strip invisible SEC iXBRL artifacts."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u200b", "").replace("\ufeff", "")
    lines = [WHITESPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(line for line in lines if line)
    return MULTI_NEWLINE_RE.sub("\n\n", cleaned).strip()


def _table_to_markdown(table: Tag) -> str:
    """Convert an HTML table into a compact, readable pipe-delimited block."""
    rows: list[str] = []
    for tr in table.find_all("tr"):
        cells = [
            WHITESPACE_RE.sub(" ", td.get_text(" ", strip=True)).strip()
            for td in tr.find_all(["th", "td"])
        ]
        # Drop completely empty spacer cells produced by SEC EDGAR formatting
        non_empty = [c for c in cells if c and c not in {"$"}]
        if not non_empty:
            continue
        rows.append(" | ".join(non_empty))
    if len(rows) < 2:
        return ""
    return "\n".join(rows)


def _normalize_section_title(raw_title: str) -> str:
    title = WHITESPACE_RE.sub(" ", raw_title).strip(" .:-–—")
    return title[:120] if title else "General"


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or "section"


def _is_toc_like(text: str) -> bool:
    """Heuristic to skip table-of-contents lines that only list section titles and page numbers."""
    stripped = text.strip()
    if len(stripped) < 12:
        return True
    if re.search(r"\.{3,}\s*\d+\s*$", stripped):
        return True
    return False


def _flush_section(
    sections: list[DocumentSection],
    title: str,
    paragraphs: list[str],
    page: int | None,
) -> None:
    body = clean_text("\n\n".join(paragraphs))
    if len(body) < 80:
        return
    # Skip exact TOC headers with no prose
    if len(paragraphs) == 1 and _is_toc_like(body):
        return
    section_id = _slugify(title)
    sections.append(
        DocumentSection(
            section_id=section_id,
            section_title=title,
            text=body,
            page=page,
            is_table=False,
        )
    )


def load_html_filing(
    path: Path,
    metadata_overrides: dict,
) -> tuple[FilingMetadata, list[DocumentSection]]:
    """Extract structured sections and tables from an SEC EDGAR HTML Form 10-K."""
    raw = path.read_bytes()
    doc_hash = compute_document_hash(raw)
    filing = FilingMetadata(**{**metadata_overrides, "document_hash": doc_hash})

    soup = BeautifulSoup(raw, "html.parser")
    # Remove non-content elements (inline XBRL hidden headers, scripts, styles)
    for tag in soup.find_all(["script", "style", "noscript", "ix:header", "ix:hidden"]):
        tag.decompose()

    # Check if body exists
    root = soup.body or soup
    sections: list[DocumentSection] = []
    current_title = "Cover / Summary"
    current_paragraphs: list[str] = []
    current_page: int | None = None

    # Walk block-level elements in document order without duplicating nested blocks
    seen_tables: set[int] = set()
    for elem in root.find_all(["p", "div", "h1", "h2", "h3", "h4", "table", "hr"]):
        # Skip elements inside already-processed tables
        if any(id(parent) in seen_tables for parent in elem.parents):
            continue

        if elem.name == "hr":
            continue

        if elem.name == "table":
            seen_tables.add(id(elem))
            table_text = _table_to_markdown(elem)
            if len(table_text) >= 120:
                # Keep substantial tables as dedicated sections so they are not split arbitrarily
                _flush_section(sections, current_title, current_paragraphs, current_page)
                current_paragraphs = []
                sections.append(
                    DocumentSection(
                        section_id=f"{_slugify(current_title)}-table",
                        section_title=current_title,
                        text=table_text,
                        page=current_page,
                        is_table=True,
                    )
                )
            continue

        # For divs, only inspect leaf-ish divs that don't wrap other block tags
        if elem.name == "div" and elem.find(["p", "div", "table", "h1", "h2", "h3", "h4"]):
            continue

        text = clean_text(elem.get_text(" ", strip=True))
        if not text:
            continue

        # Track printed SEC page numbers when standalone numeric markers appear
        if re.fullmatch(r"\d{1,3}", text):
            page_num = int(text)
            if 1 <= page_num <= 250:
                current_page = page_num
            continue

        # Detect Form 10-K Item headings
        if len(text) <= 130 and ITEM_PATTERN.match(text):
            # Ignore pure TOC entries like "Item 1. Business 1"
            if re.search(r"\b\d{1,3}$", text) and not re.search(r"Item\s+\d+[A-Z]?$", text, re.I):
                continue
            _flush_section(sections, current_title, current_paragraphs, current_page)
            current_title = _normalize_section_title(text)
            current_paragraphs = []
            continue

        if len(text) >= 25:
            current_paragraphs.append(text)

    _flush_section(sections, current_title, current_paragraphs, current_page)
    return filing, sections


def load_pdf_filing(
    path: Path,
    metadata_overrides: dict,
) -> tuple[FilingMetadata, list[DocumentSection]]:
    """Extract structured sections with page numbers from a PDF financial report.

    Requires optional dependency `pypdf`. Raises RuntimeError with clear install instructions
    if `pypdf` is not installed.
    """
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "PDF ingestion requires optional dependency 'pypdf'. Install with: uv sync --group rag"
        ) from exc

    raw = path.read_bytes()
    doc_hash = compute_document_hash(raw)
    filing = FilingMetadata(**{**metadata_overrides, "document_hash": doc_hash})

    reader = PdfReader(str(path))
    sections: list[DocumentSection] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = clean_text(page.extract_text() or "")
        if len(text) < 40:
            continue
        sections.append(
            DocumentSection(
                section_id=f"page-{idx}",
                section_title=f"Page {idx}",
                text=text,
                page=idx,
                is_table=False,
            )
        )
    return filing, sections


def load_filing(
    path: Path,
    metadata_overrides: dict,
) -> tuple[FilingMetadata, list[DocumentSection]]:
    """Dispatch HTML or PDF loading by file extension."""
    suffix = path.suffix.lower()
    if suffix in {".htm", ".html"}:
        return load_html_filing(path, metadata_overrides)
    if suffix == ".pdf":
        return load_pdf_filing(path, metadata_overrides)
    raise ValueError(f"Unsupported filing format: {suffix}. Expected .htm, .html, or .pdf.")


def is_priority_section(section_title: str) -> bool:
    """Return True if a section belongs to core business/risk/MD&A disclosures."""
    lower = section_title.lower().strip()
    return any(lower.startswith(prefix) for prefix in PRIORITY_ITEM_KEYWORDS)
