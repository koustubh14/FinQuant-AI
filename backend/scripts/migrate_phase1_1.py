"""Phase 1.1 deterministic migration:
- Split TATAMOTORS into TATAMOTORS_LEGACY, TMPV, and TMCV across registry, manifest, chunks, and FAISS metadata.
- Record verified NSE archive / IR URLs (honestly marking inaccessible HTTP 403 / timeout URLs).
- Ingest newly accessible TMCV Q4 FY2026 press release PDF (explicitly tagged non-audited press_release).
- Append only new vectors to the persisted FAISS index (preserving all existing 4,764 vectors).
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import faiss
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.rag.dense_store import FaissDenseStore  # noqa: E402
from app.research.index import (  # noqa: E402
    CORPUS_INDEX_PATH,
    INDEX_MANIFEST_PATH,
    MANIFEST_PATH,
    IndiaResearchIndex,
)
from app.research.ingest import ingest_manifest_entry  # noqa: E402
from app.research.registry import save_default_companies  # noqa: E402
from app.research.schemas import DocumentManifestEntry, ResearchChunk  # noqa: E402

DOC_REMAP = {
    "TATAMOTORS-AR-FY2024-25": (
        "TATAMOTORS-LEGACY-AR-FY2024-25",
        "IND-TATAMOTORS-LEGACY-INE155A01022",
        "TATAMOTORS_LEGACY",
        "Tata Motors Limited (pre-demerger combined entity)",
        "INE155A01022",
    ),
    "TATAMOTORS-QR-Q1FY26": (
        "TATAMOTORS-LEGACY-QR-Q1FY26",
        "IND-TATAMOTORS-LEGACY-INE155A01022",
        "TATAMOTORS_LEGACY",
        "Tata Motors Limited (pre-demerger combined entity)",
        "INE155A01022",
    ),
    "TATAMOTORS-QR-Q4FY25": (
        "TATAMOTORS-LEGACY-QR-Q4FY25",
        "IND-TATAMOTORS-LEGACY-INE155A01022",
        "TATAMOTORS_LEGACY",
        "Tata Motors Limited (pre-demerger combined entity)",
        "INE155A01022",
    ),
    "TATAMOTORS-AR-FY2025-26": (
        "TMPV-AR-FY2025-26",
        "IND-TMPV-INE155A01022",
        "TMPV",
        "Tata Motors Passenger Vehicles Limited",
        "INE155A01022",
    ),
    "TATAMOTORS-QR-Q2FY27": (
        "TMCV-QR-Q2FY27",
        "IND-TMCV-INE1TAE01010",
        "TMCV",
        "Tata Motors Limited (Commercial Vehicles)",
        "INE1TAE01010",
    ),
    "TATAMOTORS-QR-Q3FY26": (
        "TMCV-QR-Q3FY26",
        "IND-TMCV-INE1TAE01010",
        "TMCV",
        "Tata Motors Limited (Commercial Vehicles)",
        "INE1TAE01010",
    ),
}

URL_UPDATES = {
    "HDFCBANK-AR-FY2025-26": (
        "https://nsearchives.nseindia.com/annual_reports/AR_29735_HDFCBANK_2025_2026_A_12667766_11072026001055.pdf",
        "inaccessible",
        "NSE Archives ReadTimeout on respectful automated probe; download manually in browser and ingest via --local-pdf.",
    ),
    "HDFCBANK-AR-FY2024-25": (
        "https://nsearchives.nseindia.com/corporate/HDFCBANK_25072025215002_SE20252680L.pdf",
        "inaccessible",
        "NSE Archives WinError 10054 reset on respectful automated probe; download manually and ingest via --local-pdf.",
    ),
    "TCS-AR-FY2025-26": (
        "https://nsearchives.nseindia.com/annual_reports/AR_29263_TCS_2025_2026_A_17427580_15052026234830.pdf",
        "inaccessible",
        "NSE Archives ReadTimeout on respectful automated probe; download manually and ingest via --local-pdf.",
    ),
    "TCS-AR-FY2024-25": (
        "https://nsearchives.nseindia.com/corporate/TCS_27052025231330_Int_Annual_Report_2024_25.pdf",
        "inaccessible",
        "NSE Archives WinError 10054 reset on respectful automated probe; download manually and ingest via --local-pdf.",
    ),
    "INFY-AR-FY2025-26": (
        "https://www.infosys.com/investors/reports-filings/annual-report/annual/documents/infosys-ar-26.pdf",
        "inaccessible",
        "HTTP 403 accessing official IR PDF (respecting access control); download manually and ingest via --local-pdf.",
    ),
    "INFY-AR-FY2024-25": (
        "https://www.infosys.com/investors/reports-filings/annual-report/annual/documents/infosys-ar-25.pdf",
        "inaccessible",
        "HTTP 403 accessing official IR PDF (respecting access control); download manually and ingest via --local-pdf.",
    ),
}

NEW_ENTRIES = [
    DocumentManifestEntry(
        document_id="TMCV-PR-Q4FY26",
        company_id="IND-TMCV-INE1TAE01010",
        legal_issuer="Tata Motors Limited (Commercial Vehicles)",
        ticker="TMCV",
        exchange="NSE/BSE",
        isin="INE1TAE01010",
        document_type="corporate_announcement",
        source_subtype="press_release",
        is_audited=False,
        financial_year="FY2025-26",
        reporting_period_start="2026-01-01",
        reporting_period_end="2026-03-31",
        publication_date="2026-05-01",
        standalone_or_consolidated="consolidated",
        document_title="Tata Motors (CV) Q4 FY2026 Press Release (Non-Audited)",
        source_url="https://cv.tatamotors.com/assets/cv/files/2026-05/Tata%20Motors%20Press%20Release%20Q4%20FY%2026.pdf",
        file_format="pdf",
        extraction_status="pending",
    ),
    DocumentManifestEntry(
        document_id="TMCV-QR-Q1FY27-IXBRL",
        company_id="IND-TMCV-INE1TAE01010",
        legal_issuer="Tata Motors Limited (Commercial Vehicles)",
        ticker="TMCV",
        exchange="NSE/BSE",
        isin="INE1TAE01010",
        document_type="quarterly_results",
        source_subtype="integrated_filing_ixbrl",
        is_audited=False,
        financial_year="FY2026-27",
        reporting_period_start="2026-04-01",
        reporting_period_end="2026-06-30",
        filing_date="2026-08-12",
        standalone_or_consolidated="both",
        document_title="TMCV Q1 FY2027 IndAS Integrated Filing (iXBRL)",
        source_url="https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_185698_12082026162050_iXBRL_WEB.html",
        file_format="html",
        extraction_status="inaccessible",
        failure_reason="NSE Archives WinError 10054 reset on automated probe; download manually and ingest via --local-pdf (supports iXBRL HTML).",
    ),
    DocumentManifestEntry(
        document_id="TMCV-QR-Q2FY27-IXBRL",
        company_id="IND-TMCV-INE1TAE01010",
        legal_issuer="Tata Motors Limited (Commercial Vehicles)",
        ticker="TMCV",
        exchange="NSE/BSE",
        isin="INE1TAE01010",
        document_type="quarterly_results",
        source_subtype="integrated_filing_ixbrl",
        is_audited=False,
        financial_year="FY2026-27",
        reporting_period_start="2026-07-01",
        reporting_period_end="2026-09-30",
        filing_date="2026-10-23",
        standalone_or_consolidated="both",
        document_title="TMCV Q2 FY2027 IndAS Integrated Filing (iXBRL)",
        source_url="https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_203496_23102026161338_iXBRL_WEB.html",
        file_format="html",
        extraction_status="inaccessible",
        failure_reason="NSE Archives ReadTimeout on automated probe; download manually and ingest via --local-pdf (supports iXBRL HTML).",
    ),
    DocumentManifestEntry(
        document_id="TMPV-QR-Q2FY27-IXBRL",
        company_id="IND-TMPV-INE155A01022",
        legal_issuer="Tata Motors Passenger Vehicles Limited",
        ticker="TMPV",
        exchange="NSE/BSE",
        isin="INE155A01022",
        document_type="quarterly_results",
        source_subtype="integrated_filing_ixbrl",
        is_audited=False,
        financial_year="FY2026-27",
        reporting_period_start="2026-07-01",
        reporting_period_end="2026-09-30",
        filing_date="2026-11-13",
        standalone_or_consolidated="both",
        document_title="TMPV Q2 FY2027 IndAS Integrated Filing (iXBRL)",
        source_url="https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_213550_13112026171915_iXBRL_WEB.html",
        file_format="html",
        extraction_status="inaccessible",
        failure_reason="NSE Archives ReadTimeout on automated probe; download manually and ingest via --local-pdf (supports iXBRL HTML).",
    ),
    DocumentManifestEntry(
        document_id="TMPV-QR-Q1FY27",
        company_id="IND-TMPV-INE155A01022",
        legal_issuer="Tata Motors Passenger Vehicles Limited",
        ticker="TMPV",
        exchange="NSE/BSE",
        isin="INE155A01022",
        document_type="quarterly_results",
        financial_year="FY2026-27",
        reporting_period_start="2026-04-01",
        reporting_period_end="2026-06-30",
        standalone_or_consolidated="consolidated",
        document_title="TMPV Q1 FY2027 Financial Results (Manual URL Required)",
        source_url=None,
        extraction_status="pending_manual_url",
    ),
    DocumentManifestEntry(
        document_id="TMPV-QR-Q4FY26",
        company_id="IND-TMPV-INE155A01022",
        legal_issuer="Tata Motors Passenger Vehicles Limited",
        ticker="TMPV",
        exchange="NSE/BSE",
        isin="INE155A01022",
        document_type="quarterly_results",
        financial_year="FY2025-26",
        reporting_period_start="2026-01-01",
        reporting_period_end="2026-03-31",
        standalone_or_consolidated="consolidated",
        document_title="TMPV Q4 FY2026 Financial Results (Manual URL Required)",
        source_url=None,
        extraction_status="pending_manual_url",
    ),
]


def main() -> None:
    save_default_companies()
    raw_docs = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    raw_chunks = json.loads(CORPUS_INDEX_PATH.read_text(encoding="utf-8"))

    updated_docs: list[DocumentManifestEntry] = []
    for d in raw_docs:
        doc_id = d["document_id"]
        if doc_id in DOC_REMAP:
            new_id, new_cid, new_ticker, new_issuer, new_isin = DOC_REMAP[doc_id]
            d["document_id"] = new_id
            d["company_id"] = new_cid
            d["ticker"] = new_ticker
            d["legal_issuer"] = new_issuer
            d["isin"] = new_isin
            if new_id == "TMPV-AR-FY2025-26":
                d["source_subtype"] = "annual_report"
                d["is_audited"] = True
        if doc_id in URL_UPDATES:
            url, status, reason = URL_UPDATES[doc_id]
            d["source_url"] = url
            d["extraction_status"] = status
            d["failure_reason"] = reason
        updated_docs.append(DocumentManifestEntry.model_validate(d))

    # Avoid duplicating already-added entries on re-run
    existing_ids = {d.document_id for d in updated_docs}
    filings_dir = ROOT / "data" / "india_filings"
    new_chunks: list[ResearchChunk] = []

    for entry in NEW_ENTRIES:
        if entry.document_id in existing_ids:
            continue
        if entry.document_id == "TMCV-PR-Q4FY26":
            updated, extracted_chunks = ingest_manifest_entry(
                entry,
                filings_dir=filings_dir,
                max_pages=0,
                max_chunks_per_doc=0,
            )
            print(
                f"[{updated.extraction_status}] {updated.document_id} | "
                f"pages {updated.extracted_page_count}/{updated.page_count or 0} | "
                f"chunks={len(extracted_chunks)}"
            )
            updated_docs.append(updated)
            new_chunks.extend(extracted_chunks)
        else:
            updated_docs.append(entry)

    # Re-map chunk identities in place (text & FAISS order preserved!)
    updated_chunks: list[ResearchChunk] = []
    for c in raw_chunks:
        doc_id = c["document_id"]
        if doc_id in DOC_REMAP:
            new_id, new_cid, new_ticker, new_issuer, _ = DOC_REMAP[doc_id]
            c["document_id"] = new_id
            c["company_id"] = new_cid
            c["ticker"] = new_ticker
            c["legal_issuer"] = new_issuer
        updated_chunks.append(ResearchChunk.model_validate(c))

    # Append newly extracted chunks from TMCV-PR-Q4FY26
    updated_chunks.extend(new_chunks)

    # Update persisted FAISS index metadata + append ONLY new chunk embeddings
    faiss_dir = ROOT / "data" / "india_faiss_index"
    manifest_file = faiss_dir / "manifest.json"
    index_file = faiss_dir / "index.faiss"
    if manifest_file.exists() and index_file.exists():
        f_manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        f_index = faiss.read_index(str(index_file))
        existing_meta = f_manifest["chunk_metadata"]
        for m in existing_meta:
            pass
        # Rewrite metadata list directly from updated_chunks[:len(existing_meta)]
        base_len = len(existing_meta)
        f_manifest["chunk_metadata"] = [
            {
                "chunk_id": c.chunk_id,
                "ticker": c.ticker,
                "fiscal_year": c.financial_year,
                "document_type": c.document_type,
                "document_hash": c.document_checksum,
                "section": c.section,
            }
            for c in updated_chunks[:base_len]
        ]

        if new_chunks:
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

    # Save updated manifests and corpus index
    idx = IndiaResearchIndex(
        corpus_path=CORPUS_INDEX_PATH,
        manifest_path=MANIFEST_PATH,
        index_manifest_path=INDEX_MANIFEST_PATH,
        faiss_dir=faiss_dir,
    )
    idx.documents = updated_docs
    idx.doc_by_id = {d.document_id: d for d in updated_docs}
    idx.chunks = updated_chunks
    idx.chunk_by_id = {c.chunk_id: c for c in updated_chunks}
    im = idx.save(build_faiss=False)

    by_issuer: dict[str, dict] = {}
    for d in updated_docs:
        row = by_issuer.setdefault(
            d.ticker,
            {
                "legal_issuer": d.legal_issuer,
                "registered": 0,
                "extracted": 0,
                "inaccessible": 0,
                "pending": 0,
                "chunks": 0,
            },
        )
        row["registered"] += 1
        if d.extraction_status in {"extracted", "partial_ocr_required"}:
            row["extracted"] += 1
        elif d.extraction_status == "inaccessible":
            row["inaccessible"] += 1
        else:
            row["pending"] += 1
    for c in updated_chunks:
        by_issuer[c.ticker]["chunks"] += 1

    print(
        json.dumps(
            {
                "status": "ok",
                "by_issuer": by_issuer,
                "new_chunks_added": len(new_chunks),
                "index_manifest": im.model_dump(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
