"""CLI to ingest India-first official filings with full-document extraction and FAISS indexing."""

import argparse
import json
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.research.index import (  # noqa: E402
    CORPUS_INDEX_PATH,
    INDEX_MANIFEST_PATH,
    MANIFEST_PATH,
    IndiaResearchIndex,
)
from app.research.ingest import ingest_manifest_entry  # noqa: E402
from app.research.registry import get_company, save_default_companies  # noqa: E402
from app.research.schemas import DocumentManifestEntry  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest official Indian financial disclosures.")
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--filings-dir", type=Path, default=ROOT / "data" / "india_filings")
    parser.add_argument("--faiss-dir", type=Path, default=ROOT / "data" / "india_faiss_index")
    parser.add_argument("--max-pages", type=int, default=0, help="0 = extract ALL pages.")
    parser.add_argument(
        "--max-chunks-per-doc", type=int, default=0, help="0 = keep ALL extracted chunks."
    )
    parser.add_argument("--build-faiss", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--ticker", default=None)
    parser.add_argument("--local-pdf", type=Path, default=None)
    parser.add_argument("--document-id", default=None)
    args = parser.parse_args()

    started = time.perf_counter()
    tracemalloc.start()

    save_default_companies()
    raw_docs = json.loads(args.manifest.read_text(encoding="utf-8"))
    entries = [DocumentManifestEntry.model_validate(d) for d in raw_docs]

    idx = IndiaResearchIndex(
        corpus_path=CORPUS_INDEX_PATH,
        manifest_path=args.manifest,
        index_manifest_path=INDEX_MANIFEST_PATH,
        faiss_dir=args.faiss_dir,
    )
    chunks_by_doc: dict[str, list] = {}
    for c in idx.chunks:
        chunks_by_doc.setdefault(c.document_id, []).append(c)

    updated_entries: list[DocumentManifestEntry] = []
    stats = {"extracted": 0, "partial_ocr_required": 0, "skipped_cached": 0, "failed_or_pending": 0}

    for entry in entries:
        if args.ticker and entry.ticker.upper() != args.ticker.strip().upper():
            updated_entries.append(entry)
            continue
        if args.document_id and entry.document_id != args.document_id:
            updated_entries.append(entry)
            continue
        if entry.extraction_status in {"pending_manual_url"} and args.local_pdf is None:
            updated_entries.append(entry)
            stats["failed_or_pending"] += 1
            continue

        local_file = args.local_pdf if (args.document_id == entry.document_id) else None
        if (
            local_file is None
            and entry.original_file_path
            and not Path(entry.original_file_path).is_absolute()
        ):
            candidate = args.filings_dir / entry.ticker / entry.original_file_path
            if candidate.exists():
                entry.original_file_path = str(candidate)

        updated, new_chunks = ingest_manifest_entry(
            entry,
            filings_dir=args.filings_dir,
            local_override_path=local_file,
            max_pages=args.max_pages,
            max_chunks_per_doc=args.max_chunks_per_doc,
            force_reprocess=args.force,
        )
        if new_chunks:
            chunks_by_doc[updated.document_id] = new_chunks
            if updated.extraction_status == "extracted":
                stats["extracted"] += 1
            elif updated.extraction_status == "partial_ocr_required":
                stats["partial_ocr_required"] += 1
        elif updated.extraction_status in {
            "extracted",
            "partial_ocr_required",
        } and chunks_by_doc.get(updated.document_id):
            stats["skipped_cached"] += 1
        else:
            stats["failed_or_pending"] += 1

        updated_entries.append(updated)
        company = get_company(updated.ticker)
        print(
            f"[{updated.extraction_status}] {updated.document_id} "
            f"({company.nse_symbol if company else updated.ticker}) | "
            f"pages {updated.extracted_page_count}/{updated.page_count or 0} | "
            f"empty={len(updated.empty_pages)} failed={len(updated.failed_pages)} | "
            f"chunks={len(chunks_by_doc.get(updated.document_id, []))}"
            + (f" | {updated.failure_reason}" if updated.failure_reason else "")
        )

    idx.documents = updated_entries
    idx.doc_by_id = {d.document_id: d for d in idx.documents}
    all_chunks = []
    for d in idx.documents:
        all_chunks.extend(chunks_by_doc.get(d.document_id, []))
    idx.chunks = all_chunks
    idx.chunk_by_id = {c.chunk_id: c for c in all_chunks}

    t_faiss = time.perf_counter()
    manifest = idx.save(build_faiss=args.build_faiss)
    faiss_seconds = round(time.perf_counter() - t_faiss, 2)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    by_company: dict[str, dict] = {}
    for d in idx.documents:
        c = by_company.setdefault(
            d.ticker,
            {
                "registered": 0,
                "extracted": 0,
                "inaccessible": 0,
                "pending_manual_url": 0,
                "total_pages": 0,
                "extracted_pages": 0,
                "chunks": 0,
            },
        )
        c["registered"] += 1
        if d.extraction_status in {"extracted", "partial_ocr_required"}:
            c["extracted"] += 1
        elif d.extraction_status == "inaccessible":
            c["inaccessible"] += 1
        elif d.extraction_status == "pending_manual_url":
            c["pending_manual_url"] += 1
        c["total_pages"] += d.page_count or 0
        c["extracted_pages"] += d.extracted_page_count
        c["chunks"] += len(chunks_by_doc.get(d.document_id, []))

    summary = {
        "stats": stats,
        "total_elapsed_seconds": round(time.perf_counter() - started, 2),
        "faiss_index_seconds": faiss_seconds,
        "python_peak_memory_mb": round(peak_bytes / (1024 * 1024), 2),
        "total_pages_across_downloaded": sum(d.page_count or 0 for d in idx.documents),
        "total_extracted_pages": sum(d.extracted_page_count for d in idx.documents),
        "total_empty_ocr_pages": sum(len(d.ocr_required_pages) for d in idx.documents),
        "total_failed_pages": sum(len(d.failed_pages) for d in idx.documents),
        "by_company": by_company,
        "index_manifest": manifest.model_dump(),
    }
    report_path = ROOT / "backend" / "evaluations" / "reports" / "india_ingestion_summary.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
