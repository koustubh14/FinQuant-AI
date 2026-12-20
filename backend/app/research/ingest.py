"""Respectful, verifiable official-document ingestion pipeline.

Supports:
- Official HTTP/HTTPS URL ingestion (bounded retries, rate limiting, MIME validation, 50 MB cap)
- Local PDF or HTML ingestion
- SHA-256 duplicate detection and incremental reprocessing
- Never bypasses authentication, anti-bot gates, or access controls
"""

import hashlib
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx

from app.research.chunker import chunk_extracted_pages
from app.research.extractor import extract_document
from app.research.schemas import DocumentManifestEntry, ResearchChunk

ALLOWED_CONTENT_TYPES = (
    "application/pdf",
    "text/html",
    "application/xhtml+xml",
    "application/octet-stream",
)
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024  # 50 MB cap
USER_AGENT = "FinQuantAI-Research/1.0 (+https://github.com/koustubh14/FinQuant-AI; respectful-research-fetcher)"


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_valid_official_url(url: str) -> bool:
    parsed = urlparse(url.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _check_pdf_magic(data: bytes) -> bool:
    return data[:5] == b"%PDF-"


def download_official_document(
    url: str,
    dest_path: Path,
    *,
    timeout: float = 45.0,
    max_retries: int = 2,
    rate_limit_seconds: float = 1.0,
) -> tuple[bytes, str]:
    """Download an official public filing respectfully; returns (bytes, file_format)."""
    if not is_valid_official_url(url):
        raise ValueError(f"Invalid source URL: {url}")

    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        if attempt > 0:
            time.sleep(rate_limit_seconds * (2**attempt))
        else:
            time.sleep(rate_limit_seconds)
        try:
            with httpx.Client(
                follow_redirects=True,
                timeout=timeout,
                headers={"User-Agent": USER_AGENT},
            ) as client:
                with client.stream("GET", url) as resp:
                    if resp.status_code in {401, 403, 404}:
                        raise PermissionError(
                            f"HTTP {resp.status_code} accessing official document (respecting access control)."
                        )
                    if resp.status_code in {429, 500, 502, 503, 504}:
                        last_err = RuntimeError(f"HTTP {resp.status_code} transient error.")
                        continue
                    resp.raise_for_status()
                    ctype = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                    if ctype and not any(allowed in ctype for allowed in ALLOWED_CONTENT_TYPES):
                        raise ValueError(f"Disallowed MIME type: {ctype}")

                    chunks: list[bytes] = []
                    total = 0
                    for block in resp.iter_bytes(chunk_size=65536):
                        total += len(block)
                        if total > MAX_DOWNLOAD_BYTES:
                            raise ValueError(
                                f"Document exceeded {MAX_DOWNLOAD_BYTES // (1024 * 1024)} MB safety limit."
                            )
                        chunks.append(block)
                    data = b"".join(chunks)

            if _check_pdf_magic(data):
                fmt = "pdf"
            elif b"<html" in data[:1024].lower() or b"<!doctype html" in data[:1024].lower():
                fmt = "html"
            elif url.lower().endswith(".pdf"):
                raise ValueError("URL ended with .pdf but content failed %PDF- magic check.")
            else:
                raise ValueError("Downloaded payload is neither a valid PDF nor HTML document.")

            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(data)
            return data, fmt
        except (PermissionError, ValueError):
            raise
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Failed downloading {url} after {max_retries + 1} attempts: {last_err}")


def ingest_manifest_entry(
    entry: DocumentManifestEntry,
    *,
    filings_dir: Path,
    local_override_path: Path | None = None,
    max_pages: int = 0,
    max_chunks_per_doc: int = 0,
    force_reprocess: bool = False,
) -> tuple[DocumentManifestEntry, list[ResearchChunk]]:
    """Download (if needed), validate SHA-256, extract pages/tables, and chunk a filing."""
    updated = entry.model_copy(deep=True)
    source_path: Path | None = None

    if local_override_path is not None:
        if not local_override_path.exists():
            updated.extraction_status = "failed_download"
            updated.failure_reason = f"Local file not found: {local_override_path}"
            return updated, []
        data = local_override_path.read_bytes()
        checksum = compute_sha256(data)
        suffix = local_override_path.suffix.lower().lstrip(".")
        fmt = (
            suffix
            if suffix in {"pdf", "html", "htm"}
            else ("pdf" if _check_pdf_magic(data) else "unknown")
        )
        source_path = local_override_path
    else:
        if not updated.source_url:
            updated.extraction_status = "pending_manual_url"
            updated.failure_reason = "Official direct PDF/HTML URL not yet curated."
            return updated, []
        existing_file = Path(updated.original_file_path) if updated.original_file_path else None
        if existing_file and existing_file.exists() and not force_reprocess:
            data = existing_file.read_bytes()
            checksum = compute_sha256(data)
            if updated.sha256_checksum == checksum and updated.extraction_status in {
                "extracted",
                "partial_ocr_required",
            }:
                return updated, []  # Already ingested & checksum unchanged
            source_path = existing_file
            fmt = updated.file_format
        else:
            dest_name = f"{updated.document_id}.pdf"
            dest = filings_dir / updated.ticker / dest_name
            try:
                data, fmt = download_official_document(updated.source_url, dest)
            except PermissionError as exc:
                updated.extraction_status = "inaccessible"
                updated.failure_reason = str(exc)
                return updated, []
            except Exception as exc:
                updated.extraction_status = "failed_download"
                updated.failure_reason = str(exc)
                return updated, []
            checksum = compute_sha256(data)
            source_path = dest
            if fmt == "html":
                html_dest = dest.with_suffix(".html")
                dest.rename(html_dest)
                source_path = html_dest

    updated.sha256_checksum = checksum
    updated.file_format = fmt  # type: ignore[assignment]
    updated.original_file_path = source_path.name if source_path else None
    updated.downloaded_at = datetime.now(timezone.utc).isoformat()

    try:
        pages, total_pages, empty_pages, ocr_pages, failed_pages, method = extract_document(
            source_path,
            max_pages=max_pages if max_pages > 0 else None,
            default_basis=updated.standalone_or_consolidated,
        )
        updated.page_count = total_pages
        updated.extracted_page_count = sum(1 for p in pages if p.has_text)
        updated.empty_pages = empty_pages
        updated.ocr_required_pages = ocr_pages
        updated.failed_pages = failed_pages
        updated.extraction_method = method

        chunks = chunk_extracted_pages(
            updated,
            pages,
            max_chunks_per_doc=max_chunks_per_doc,
        )
        if not chunks:
            updated.extraction_status = "partial_ocr_required" if ocr_pages else "failed_extraction"
            updated.failure_reason = (
                "No extractable text found (OCR required)."
                if ocr_pages
                else "Extraction produced zero chunks."
            )
            return updated, []

        has_gaps = bool(ocr_pages or failed_pages)
        updated.extraction_status = "partial_ocr_required" if has_gaps else "extracted"
        notes: list[str] = []
        if ocr_pages:
            notes.append(f"{len(ocr_pages)} page(s) empty/scanned (OCR required)")
        if failed_pages:
            notes.append(f"{len(failed_pages)} page(s) failed extraction")
        updated.failure_reason = "; ".join(notes) + "." if notes else None
        return updated, chunks
    except Exception as exc:
        updated.extraction_status = "failed_extraction"
        updated.failure_reason = str(exc)
        return updated, []
