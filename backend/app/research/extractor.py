"""Financial PDF/HTML extractor preserving page boundaries, sections, tables, and units."""

import re
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from app.research.schemas import ExtractedPage, ReportingBasis

INDIAN_ANNUAL_REPORT_SECTIONS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Management Discussion and Analysis",
        re.compile(r"\bmanagement(?:'|’)?s?\s+discussion\s+(?:and|&)\s+analysis\b|\bmd&a\b", re.I),
    ),
    (
        "Independent Auditor's Report",
        re.compile(
            r"\bindependent\s+auditor(?:'|’)?s?\s+report\b|\bauditor(?:'|’)?s\s+report\b", re.I
        ),
    ),
    (
        "Corporate Governance Report",
        re.compile(r"\b(?:report\s+on\s+)?corporate\s+governance\b", re.I),
    ),
    (
        "Directors' Report",
        re.compile(r"\b(?:board(?:'|’)?s?\s+report|directors(?:'|’)?\s+report)\b", re.I),
    ),
    (
        "Related Party Disclosures",
        re.compile(r"\brelated\s+party\s+(?:disclosures|transactions)\b", re.I),
    ),
    (
        "Risk Management",
        re.compile(r"\brisk\s+management\b|\bkey\s+risks\b|\bprincipal\s+risks\b", re.I),
    ),
    (
        "Cash Flow Statement",
        re.compile(r"\bstatement\s+of\s+cash\s+flows?\b|\bcash\s+flow\s+statement\b", re.I),
    ),
    (
        "Balance Sheet",
        re.compile(r"\bbalance\s+sheet\b", re.I),
    ),
    (
        "Profit and Loss Statement",
        re.compile(r"\bstatement\s+of\s+profit\s+(?:and|&)\s+loss\b|\bincome\s+statement\b", re.I),
    ),
    (
        "Notes to Financial Statements",
        re.compile(
            r"\bnotes\s+(?:forming\s+part\s+of|to)\s+(?:the\s+)?(?:consolidated\s+|standalone\s+)?financial\s+statements\b",
            re.I,
        ),
    ),
    (
        "Financial Statements",
        re.compile(r"\bfinancial\s+statements\b|\bfinancial\s+results\b", re.I),
    ),
    (
        "Business Overview",
        re.compile(
            r"\bbusiness\s+overview\b|\bcompany\s+overview\b|\babout\s+(?:us|the\s+company)\b|\bsegment\s+performance\b",
            re.I,
        ),
    ),
)

UNITS_RE = re.compile(
    r"(\(?\s*(?:₹|rs\.?|inr|usd|\$)\s*(?:in\s+)?(?:crores?|lakhs?|millions?|billions?)\s*\)?|"
    r"in\s+(?:crores?|lakhs?|millions?|billions?)|"
    r"%\s*change|basis\s+points)",
    re.I,
)
WHITESPACE_RE = re.compile(r"[ \t\u00a0]+")
MULTI_NUM_LINE_RE = re.compile(r"(?:-?\d[\d,]*(?:\.\d+)?%?[\s|]+){2,}-?\d[\d,]*(?:\.\d+)?%?")


def detect_reporting_basis(text: str, default: ReportingBasis = "unknown") -> ReportingBasis:
    lower = text[:2000].lower()
    has_cons = "consolidated" in lower
    has_std = "standalone" in lower
    if has_cons and has_std:
        return "both"
    if has_cons:
        return "consolidated"
    if has_std:
        return "standalone"
    return default


def detect_section(text: str, current_section: str) -> str:
    header_window = text[:450]
    for label, pattern in INDIAN_ANNUAL_REPORT_SECTIONS:
        if pattern.search(header_window):
            return label
    return current_section


def detect_units(text: str) -> str | None:
    match = UNITS_RE.search(text[:500])
    return match.group(0).strip(" ()") if match else None


def _detect_text_tables(page_text: str) -> list[dict]:
    """Identify table-like numeric blocks inside extracted PDF page text without discarding them."""
    lines = [line.strip() for line in page_text.splitlines() if line.strip()]
    tables: list[dict] = []
    block: list[str] = []
    title: str | None = None

    def flush() -> None:
        nonlocal block, title
        if len(block) >= 3:
            body = "\n".join(block)
            tables.append(
                {
                    "title": title,
                    "units": detect_units((title or "") + "\n" + body),
                    "text": body,
                }
            )
        block = []
        title = None

    for idx, line in enumerate(lines):
        if MULTI_NUM_LINE_RE.search(line) or line.count("|") >= 2:
            if not block and idx > 0 and len(lines[idx - 1]) <= 120:
                title = lines[idx - 1]
            block.append(line)
        else:
            flush()
    flush()
    return tables


def extract_pdf_pages(
    path: Path,
    *,
    max_pages: int | None = None,
    default_basis: ReportingBasis = "unknown",
) -> tuple[list[ExtractedPage], int, list[int], list[int], str]:
    """Extract PDF pages with section detection, table detection, and scanned-page flags."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "PDF extraction requires optional dependency 'pypdf'. Install with: uv sync --group pdf"
        ) from exc

    reader = PdfReader(str(path))
    total_pages = len(reader.pages)
    limit = min(total_pages, max_pages) if (max_pages and max_pages > 0) else total_pages
    pages: list[ExtractedPage] = []
    empty_pages: list[int] = []
    ocr_required_pages: list[int] = []
    failed_pages: list[int] = []
    current_section = "Cover / Summary"

    for page_idx in range(limit):
        page_num = page_idx + 1
        try:
            raw = reader.pages[page_idx].extract_text() or ""
        except Exception:
            failed_pages.append(page_num)
            pages.append(
                ExtractedPage(
                    page_number=page_num,
                    text="",
                    section=current_section,
                    tables=[],
                    has_text=False,
                    ocr_required=False,
                    consolidated_or_standalone=default_basis,
                )
            )
            continue
        cleaned_lines = [WHITESPACE_RE.sub(" ", ln).strip() for ln in raw.splitlines()]
        text = "\n".join(ln for ln in cleaned_lines if ln).strip()

        if len(text) < 25:
            empty_pages.append(page_num)
            ocr_required_pages.append(page_num)
            pages.append(
                ExtractedPage(
                    page_number=page_num,
                    text="",
                    section=current_section,
                    tables=[],
                    has_text=False,
                    ocr_required=True,
                    consolidated_or_standalone=default_basis,
                )
            )
            continue

        current_section = detect_section(text, current_section)
        basis = detect_reporting_basis(text, default=default_basis)
        tables = _detect_text_tables(text)
        pages.append(
            ExtractedPage(
                page_number=page_num,
                text=text,
                section=current_section,
                tables=tables,
                has_text=True,
                ocr_required=False,
                consolidated_or_standalone=basis,
            )
        )

    return pages, total_pages, empty_pages, ocr_required_pages, failed_pages, "pypdf-text-tables-v1"


def _html_table_text(table: Tag) -> str:
    rows: list[str] = []
    for tr in table.find_all("tr"):
        cells = [
            WHITESPACE_RE.sub(" ", td.get_text(" ", strip=True)).strip()
            for td in tr.find_all(["th", "td"])
        ]
        non_empty = [c for c in cells if c]
        if non_empty:
            rows.append(" | ".join(non_empty))
    return "\n".join(rows) if len(rows) >= 2 else ""


def extract_html_pages(
    path: Path,
    *,
    default_basis: ReportingBasis = "unknown",
) -> tuple[list[ExtractedPage], int, list[int], list[int], list[int], str]:
    """Extract structured sections and tables from HTML investor disclosures."""
    soup = BeautifulSoup(path.read_bytes(), "html.parser")
    for tag in soup.find_all(["script", "style", "noscript", "nav", "footer"]):
        tag.decompose()
    root = soup.body or soup
    paragraphs: list[str] = []
    tables: list[dict] = []
    for table in root.find_all("table"):
        t_text = _html_table_text(table)
        if len(t_text) >= 60:
            tables.append({"title": None, "units": detect_units(t_text), "text": t_text})
            table.decompose()
    text = "\n".join(
        WHITESPACE_RE.sub(" ", ln).strip()
        for ln in root.get_text("\n", strip=True).splitlines()
        if ln.strip()
    )
    if len(text) < 25 and not tables:
        return (
            [
                ExtractedPage(
                    page_number=1,
                    text="",
                    section="Empty HTML",
                    has_text=False,
                    ocr_required=False,
                    consolidated_or_standalone=default_basis,
                )
            ],
            1,
            [1],
            [],
            [],
            "bs4-html-v1",
        )
    paragraphs.append(text)
    return (
        [
            ExtractedPage(
                page_number=1,
                text="\n".join(paragraphs),
                section=detect_section(text, "Disclosure"),
                tables=tables,
                has_text=True,
                ocr_required=False,
                consolidated_or_standalone=detect_reporting_basis(text, default=default_basis),
            )
        ],
        1,
        [],
        [],
        [],
        "bs4-html-v1",
    )


def _parse_ixbrl_contexts(soup: BeautifulSoup) -> tuple[dict[str, str], dict[str, str]]:
    """Extract XBRL context period labels and entity identifiers from ix:header/xbrli:context."""
    periods: dict[str, str] = {}
    entities: dict[str, str] = {}
    for ctx in soup.find_all(["xbrli:context", "context"]):
        cid = ctx.get("id") or ""
        if not cid:
            continue
        ent = ctx.find(["xbrli:identifier", "identifier"])
        if ent:
            entities[cid] = WHITESPACE_RE.sub(" ", ent.get_text(" ", strip=True)).strip()
        instant = ctx.find(["xbrli:instant", "instant"])
        if instant:
            periods[cid] = f"as of {instant.get_text(strip=True)}"
            continue
        start = ctx.find(["xbrli:startdate", "startdate"])
        end = ctx.find(["xbrli:enddate", "enddate"])
        if start and end:
            periods[cid] = f"{start.get_text(strip=True)}..{end.get_text(strip=True)}"
    return periods, entities


def _parse_ixbrl_units(soup: BeautifulSoup) -> dict[str, str]:
    units: dict[str, str] = {}
    for u in soup.find_all(["xbrli:unit", "unit"]):
        uid = u.get("id") or ""
        meas = u.find(["xbrli:measure", "measure"])
        if uid and meas:
            units[uid] = meas.get_text(strip=True).split(":")[-1]
    return units


def extract_ixbrl_pages(
    path: Path,
    *,
    default_basis: ReportingBasis = "unknown",
) -> tuple[list[ExtractedPage], int, list[int], list[int], list[int], str]:
    """Extract structured inline XBRL facts (context, period, entity, unit, scale, sign) and tables."""
    raw = path.read_bytes()
    soup = BeautifulSoup(raw, "html.parser")
    periods, entities = _parse_ixbrl_contexts(soup)
    unit_map = _parse_ixbrl_units(soup)

    # Now decompose hidden headers before reading visible body text
    for tag in soup.find_all(["script", "style", "noscript", "ix:header", "ix:hidden"]):
        tag.decompose()

    fact_records: list[dict[str, str]] = []
    fact_lines: list[str] = []
    for tag in soup.find_all(["ix:nonfraction", "ix:nonnumeric"]):
        name = tag.get("name") or ""
        raw_val = WHITESPACE_RE.sub(" ", tag.get_text(" ", strip=True)).strip()
        if not name or not raw_val:
            continue
        ctx = tag.get("contextref") or ""
        unit_ref = tag.get("unitref") or ""
        unit_label = unit_map.get(unit_ref, unit_ref)
        scale = str(tag.get("scale") or "")
        sign = str(tag.get("sign") or "")
        decimals = str(tag.get("decimals") or "")
        period = periods.get(ctx, ctx)
        entity = entities.get(ctx, "")
        short_name = name.split(":")[-1]
        signed_val = f"-{raw_val}" if sign == "-" and not raw_val.startswith("-") else raw_val
        meta_parts = [
            p
            for p in [
                period,
                f"unit={unit_label}" if unit_label else "",
                f"scale=10^{scale}" if scale else "",
                f"dec={decimals}" if decimals else "",
                f"entity={entity}" if entity else "",
            ]
            if p
        ]
        fact_records.append(
            {
                "name": name,
                "context": ctx,
                "period": period,
                "entity": entity,
                "unit": unit_label,
                "scale": scale,
                "sign": sign,
                "value": signed_val,
            }
        )
        fact_lines.append(f"{short_name} | {signed_val} | {'; '.join(meta_parts)}")

    root = soup.body or soup
    tables: list[dict] = []
    if fact_lines:
        tables.append(
            {
                "title": "Inline XBRL Tagged Financial Facts (Structured)",
                "units": detect_units("\n".join(fact_lines[:30])),
                "text": "\n".join(fact_lines[:250]),
                "facts": fact_records[:250],
            }
        )
    for table in root.find_all("table"):
        t_text = _html_table_text(table)
        if len(t_text) >= 60:
            tables.append({"title": None, "units": detect_units(t_text), "text": t_text})
            table.decompose()

    text = "\n".join(
        WHITESPACE_RE.sub(" ", ln).strip()
        for ln in root.get_text("\n", strip=True).splitlines()
        if ln.strip()
    )
    if len(text) < 25 and not tables:
        return (
            [
                ExtractedPage(
                    page_number=1,
                    text="",
                    section="Empty iXBRL",
                    has_text=False,
                    ocr_required=False,
                    consolidated_or_standalone=default_basis,
                )
            ],
            1,
            [1],
            [],
            [],
            "bs4-ixbrl-v2",
        )
    return (
        [
            ExtractedPage(
                page_number=1,
                text=text,
                section=detect_section(text, "Financial Results (iXBRL)"),
                tables=tables,
                has_text=True,
                ocr_required=False,
                consolidated_or_standalone=detect_reporting_basis(text, default=default_basis),
            )
        ],
        1,
        [],
        [],
        [],
        "bs4-ixbrl-v2",
    )


def extract_document(
    path: Path,
    *,
    max_pages: int | None = None,
    default_basis: ReportingBasis = "unknown",
) -> tuple[list[ExtractedPage], int, list[int], list[int], list[int], str]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_pdf_pages(path, max_pages=max_pages, default_basis=default_basis)
    if suffix in {".html", ".htm"}:
        head = path.read_bytes()[:8192].lower()
        if b"ix:nonfraction" in head or b"ix:header" in head or b"ixbrl" in path.name.lower():
            return extract_ixbrl_pages(path, default_basis=default_basis)
        return extract_html_pages(path, default_basis=default_basis)
    raise ValueError(f"Unsupported file format: {suffix}")
