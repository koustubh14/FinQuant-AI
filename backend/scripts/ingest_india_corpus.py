"""CLI to ingest India-first official filings from source_manifest.json and build FAISS index."""

import argparse
import json
import sys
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
    parser.add_argument("--max-pages", type=int, default=60)
    parser.add_argument("--max-chunks-per-doc", type=int, default=30)
    parser.add_argument("--build-faiss", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--ticker", default=None, help="Optional single ticker filter.")
    parser.add_argument("--local-pdf", type=Path, default=None, help="Manual local PDF override.")
    parser.add_argument("--document-id", default=None, help="Target document_id for --local-pdf.")
    args = parser.parse_args()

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
        # Also resolve existing downloaded local file under filings_dir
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
        # Keep existing chunks if skipped due to unchanged SHA-256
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
            f"({company.nse_symbol if company else updated.ticker}) -> "
            f"{len(chunks_by_doc.get(updated.document_id, []))} chunks"
            + (f" | {updated.failure_reason}" if updated.failure_reason else "")
        )

    idx.documents = updated_entries
    idx.doc_by_id = {d.document_id: d for d in idx.documents}
    all_chunks = []
    for d in idx.documents:
        all_chunks.extend(chunks_by_doc.get(d.document_id, []))
    idx.chunks = all_chunks
    idx.chunk_by_id = {c.chunk_id: c for c in all_chunks}

    manifest = idx.save(build_faiss=args.build_faiss)
    print(
        json.dumps(
            {
                "stats": stats,
                "index_manifest": manifest.model_dump(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
