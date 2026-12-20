"""Phase 1.2 ingestion of open official alternative filings:
- Infosys (INFY) FY2025-26 & FY2024-25 Form 20-F (SEC EDGAR, public & free)
- HDFC Bank (HDFCBANK) FY2025-26 & FY2024-25 Form 20-F (SEC EDGAR, public & free)
- TMPV Q2 FY2026-27, Q1 FY2026-27 Consolidated Results & Q4 FY2025-26 Highlights PDFs
- Generates manual_download_manifest.json for remaining blocked/missing India-GAAP filings.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import faiss
import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.rag.dense_store import FaissDenseStore  # noqa: E402
from app.research.chunker import chunk_extracted_pages  # noqa: E402
from app.research.extractor import extract_document  # noqa: E402
from app.research.index import (  # noqa: E402
    CORPUS_INDEX_PATH,
    INDEX_MANIFEST_PATH,
    MANIFEST_PATH,
    IndiaResearchIndex,
)
from app.research.ingest import compute_sha256, ingest_manifest_entry  # noqa: E402
from app.research.schemas import DocumentManifestEntry, ResearchChunk  # noqa: E402

SEC_UA = "FinQuantAI research@finquant-ai.local"

SEC_20F_FILINGS = [
    DocumentManifestEntry(
        document_id="INFY-20F-FY2025-26",
        company_id="IND-INFY-INE009A01021",
        legal_issuer="Infosys Limited",
        ticker="INFY",
        exchange="NSE/BSE/NYSE",
        isin="INE009A01021",
        document_type="annual_report",
        source_subtype="sec_form_20f",
        is_audited=True,
        financial_year="FY2025-26",
        reporting_period_start="2025-04-01",
        reporting_period_end="2026-03-31",
        filing_date="2026-06-15",
        publication_date="2026-06-15",
        standalone_or_consolidated="consolidated",
        document_title="Infosys Limited Form 20-F Annual Report (FY2025-26, SEC EDGAR)",
        source_url="https://www.sec.gov/Archives/edgar/data/1067491/000119312526270520/infy-20260331.htm",
        file_format="htm",
        extraction_status="pending",
    ),
    DocumentManifestEntry(
        document_id="INFY-20F-FY2024-25",
        company_id="IND-INFY-INE009A01021",
        legal_issuer="Infosys Limited",
        ticker="INFY",
        exchange="NSE/BSE/NYSE",
        isin="INE009A01021",
        document_type="annual_report",
        source_subtype="sec_form_20f",
        is_audited=True,
        financial_year="FY2024-25",
        reporting_period_start="2024-04-01",
        reporting_period_end="2025-03-31",
        filing_date="2025-07-01",
        publication_date="2025-07-01",
        standalone_or_consolidated="consolidated",
        document_title="Infosys Limited Form 20-F Annual Report (FY2024-25, SEC EDGAR)",
        source_url="https://www.sec.gov/Archives/edgar/data/1067491/000095017025091925/infy-20250331.htm",
        file_format="htm",
        extraction_status="pending",
    ),
    DocumentManifestEntry(
        document_id="HDFCBANK-20F-FY2025-26",
        company_id="IND-HDFCBANK-INE040A01034",
        legal_issuer="HDFC Bank Limited",
        ticker="HDFCBANK",
        exchange="NSE/BSE/NYSE",
        isin="INE040A01034",
        document_type="annual_report",
        source_subtype="sec_form_20f",
        is_audited=True,
        financial_year="FY2025-26",
        reporting_period_start="2025-04-01",
        reporting_period_end="2026-03-31",
        filing_date="2026-07-29",
        publication_date="2026-07-29",
        standalone_or_consolidated="consolidated",
        document_title="HDFC Bank Limited Form 20-F Annual Report (FY2025-26, SEC EDGAR)",
        source_url="https://www.sec.gov/Archives/edgar/data/1144967/000119312526322004/d88195d20f.htm",
        file_format="htm",
        extraction_status="pending",
    ),
    DocumentManifestEntry(
        document_id="HDFCBANK-20F-FY2024-25",
        company_id="IND-HDFCBANK-INE040A01034",
        legal_issuer="HDFC Bank Limited",
        ticker="HDFCBANK",
        exchange="NSE/BSE/NYSE",
        isin="INE040A01034",
        document_type="annual_report",
        source_subtype="sec_form_20f",
        is_audited=True,
        financial_year="FY2024-25",
        reporting_period_start="2024-04-01",
        reporting_period_end="2025-03-31",
        filing_date="2025-07-14",
        publication_date="2025-07-14",
        standalone_or_consolidated="consolidated",
        document_title="HDFC Bank Limited Form 20-F Annual Report (FY2024-25, SEC EDGAR)",
        source_url="https://www.sec.gov/Archives/edgar/data/1144967/000119312525158722/d854075d20f.htm",
        file_format="htm",
        extraction_status="pending",
    ),
]

TMPV_QTR_PDFS = [
    DocumentManifestEntry(
        document_id="TMPV-QR-Q2FY27-PDF",
        company_id="IND-TMPV-INE155A01022",
        legal_issuer="Tata Motors Passenger Vehicles Limited",
        ticker="TMPV",
        exchange="NSE/BSE",
        isin="INE155A01022",
        document_type="quarterly_results",
        source_subtype="quarterly_results_pdf",
        is_audited=False,
        financial_year="FY2026-27",
        reporting_period_start="2026-07-01",
        reporting_period_end="2026-09-30",
        standalone_or_consolidated="consolidated",
        document_title="TMPV Q2 FY2026-27 Financial Results PDF",
        source_url="https://cars.tatamotors.com/Corporate-Section/quarterly_results/2026-2027/tmpvl-quarterly-results-q2.pdf",
        file_format="pdf",
        extraction_status="pending",
    ),
    DocumentManifestEntry(
        document_id="TMPV-QR-Q1FY27-PDF",
        company_id="IND-TMPV-INE155A01022",
        legal_issuer="Tata Motors Passenger Vehicles Limited",
        ticker="TMPV",
        exchange="NSE/BSE",
        isin="INE155A01022",
        document_type="quarterly_results",
        source_subtype="quarterly_results_pdf",
        is_audited=False,
        financial_year="FY2026-27",
        reporting_period_start="2026-04-01",
        reporting_period_end="2026-06-30",
        standalone_or_consolidated="consolidated",
        document_title="TMPV Q1 FY2026-27 Consolidated Results PDF",
        source_url="https://cars.tatamotors.com/Corporate-Section/quarterly_results/2026-2027/tmpvl-consolidated-results.pdf",
        file_format="pdf",
        extraction_status="pending",
    ),
    DocumentManifestEntry(
        document_id="TMPV-PR-Q4FY26",
        company_id="IND-TMPV-INE155A01022",
        legal_issuer="Tata Motors Passenger Vehicles Limited",
        ticker="TMPV",
        exchange="NSE/BSE",
        isin="INE155A01022",
        document_type="corporate_announcement",
        source_subtype="press_release",
        is_audited=False,
        financial_year="FY2025-26",
        reporting_period_start="2026-01-01",
        reporting_period_end="2026-03-31",
        standalone_or_consolidated="consolidated",
        document_title="TMPV Group Q4 FY2026 Key Highlights (Non-Audited)",
        source_url="https://cars.tatamotors.com/Corporate-Section/quarterly_results/2025-2026/Key-Highlights-Tata-Motors-Passenger-Vehicles-Group-Q4-FY26-Financial-Results.pdf",
        file_format="pdf",
        extraction_status="pending",
    ),
]


def _ingest_sec_20f(
    entry: DocumentManifestEntry, filings_dir: Path
) -> tuple[DocumentManifestEntry, list[ResearchChunk]]:
    dest = filings_dir / entry.ticker / f"{entry.document_id}.htm"
    updated = entry.model_copy(deep=True)
    try:
        with httpx.Client(
            follow_redirects=True, timeout=60, headers={"User-Agent": SEC_UA}
        ) as client:
            resp = client.get(updated.source_url or "")
            if resp.status_code != 200:
                updated.extraction_status = "inaccessible"
                updated.failure_reason = f"SEC EDGAR returned HTTP {resp.status_code}."
                return updated, []
            data = resp.content
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        updated.sha256_checksum = compute_sha256(data)
        updated.original_file_path = dest.name
        updated.downloaded_at = datetime.now(timezone.utc).isoformat()
        pages, total_pages, empty_pages, ocr_pages, failed_pages, method = extract_document(
            dest, default_basis="consolidated"
        )
        updated.page_count = total_pages
        updated.extracted_page_count = sum(1 for p in pages if p.has_text)
        updated.empty_pages = empty_pages
        updated.ocr_required_pages = ocr_pages
        updated.failed_pages = failed_pages
        updated.extraction_method = method
        chunks = chunk_extracted_pages(updated, pages, max_chunks_per_doc=80)
        updated.extraction_status = "extracted" if chunks else "failed_extraction"
        return updated, chunks
    except Exception as exc:
        updated.extraction_status = "failed_download"
        updated.failure_reason = str(exc)
        return updated, []


def main() -> None:
    raw_docs = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    raw_chunks = json.loads(CORPUS_INDEX_PATH.read_text(encoding="utf-8"))
    docs = [DocumentManifestEntry.model_validate(d) for d in raw_docs]
    chunks = [ResearchChunk.model_validate(c) for c in raw_chunks]
    existing_ids = {d.document_id for d in docs}
    filings_dir = ROOT / "data" / "india_filings"
    new_chunks: list[ResearchChunk] = []

    for entry in SEC_20F_FILINGS:
        if entry.document_id in existing_ids:
            continue
        upd, extracted = _ingest_sec_20f(entry, filings_dir)
        print(
            f"[{upd.extraction_status}] {upd.document_id} ({upd.ticker}) | chunks={len(extracted)} | {upd.failure_reason or 'ok'}"
        )
        docs.append(upd)
        new_chunks.extend(extracted)

    for entry in TMPV_QTR_PDFS:
        if entry.document_id in existing_ids:
            continue
        upd, extracted = ingest_manifest_entry(
            entry, filings_dir=filings_dir, max_pages=0, max_chunks_per_doc=40
        )
        print(
            f"[{upd.extraction_status}] {upd.document_id} ({upd.ticker}) | pages {upd.extracted_page_count}/{upd.page_count or 0} | chunks={len(extracted)} | {upd.failure_reason or 'ok'}"
        )
        docs.append(upd)
        new_chunks.extend(extracted)

    chunks.extend(new_chunks)

    # Append ONLY new vectors to persisted FAISS index
    faiss_dir = ROOT / "data" / "india_faiss_index"
    manifest_file = faiss_dir / "manifest.json"
    index_file = faiss_dir / "index.faiss"
    if new_chunks and manifest_file.exists() and index_file.exists():
        f_manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        f_index = faiss.read_index(str(index_file))
        dense = FaissDenseStore(faiss_dir, model_name="BAAI/bge-small-en-v1.5", device="cpu")
        encoder = dense._load_encoder()
        texts = [f"{c.section}\n{c.text}" for c in new_chunks]
        vecs = encoder.encode(
            texts, batch_size=16, normalize_embeddings=True, show_progress_bar=False
        )
        arr = np.asarray(vecs, dtype=np.float32)
        f_index.add(arr)
        f_manifest["chunk_ids"].extend([c.chunk_id for c in new_chunks])
        f_manifest["chunk_metadata"].extend(
            [
                {
                    "chunk_id": c.chunk_id,
                    "ticker": c.ticker,
                    "fiscal_year": c.financial_year,
                    "document_type": c.document_type,
                    "document_hash": c.document_checksum,
                    "section": c.section,
                }
                for c in new_chunks
            ]
        )
        f_manifest["chunk_count"] = len(f_manifest["chunk_ids"])
        f_manifest["created_at"] = datetime.now(timezone.utc).isoformat()
        faiss.write_index(f_index, str(index_file))
        manifest_file.write_text(json.dumps(f_manifest, indent=2), encoding="utf-8")

    # Save manifests and index
    idx = IndiaResearchIndex(
        corpus_path=CORPUS_INDEX_PATH,
        manifest_path=MANIFEST_PATH,
        index_manifest_path=INDEX_MANIFEST_PATH,
        faiss_dir=faiss_dir,
    )
    idx.documents = docs
    idx.doc_by_id = {d.document_id: d for d in docs}
    idx.chunks = chunks
    idx.chunk_by_id = {c.chunk_id: c for c in chunks}
    im = idx.save(build_faiss=False)

    # Write clean manual download manifest for remaining blocked/missing filings
    manual_items = [
        {
            "document_id": d.document_id,
            "ticker": d.ticker,
            "legal_issuer": d.legal_issuer,
            "document_type": d.document_type,
            "financial_year": d.financial_year,
            "official_url": d.source_url,
            "expected_filename": f"{d.document_id}.{'html' if d.file_format == 'html' else 'pdf'}",
            "status": d.extraction_status,
            "reason": d.failure_reason,
            "ingest_command": (
                f"uv run python backend/scripts/ingest_india_corpus.py "
                f"--document-id {d.document_id} "
                f"--local-pdf data/india_filings/{d.ticker}/{d.document_id}.{'html' if d.file_format == 'html' else 'pdf'} "
                f"--build-faiss"
            ),
        }
        for d in docs
        if d.extraction_status in {"inaccessible", "pending_manual_url"}
    ]
    manual_path = ROOT / "backend" / "app" / "research" / "data" / "manual_download_manifest.json"
    manual_path.write_text(json.dumps(manual_items, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "new_chunks_added": len(new_chunks),
                "manual_manifest_entries": len(manual_items),
                "index_manifest": im.model_dump(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
