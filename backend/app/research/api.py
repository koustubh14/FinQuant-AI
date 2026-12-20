"""FastAPI router for Phase 1 India-First Financial Evidence Intelligence (/api/research/*)."""

from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.config import ROOT, is_vercel_runtime
from app.research.index import IndiaResearchIndex
from app.research.registry import get_company, load_companies
from app.research.schemas import ResearchSearchRequest, ResearchSearchResponse

router = APIRouter(prefix="/api/research", tags=["India Financial Research"])


@lru_cache
def research_index() -> IndiaResearchIndex:
    faiss_dir: Path | None = None if is_vercel_runtime() else ROOT / "data" / "india_faiss_index"
    return IndiaResearchIndex(faiss_dir=faiss_dir)


@router.get("/companies")
def list_companies():
    companies = load_companies()
    return {"count": len(companies), "companies": [c.model_dump() for c in companies]}


@router.get("/companies/{ticker}")
def company_detail(ticker: str):
    company = get_company(ticker)
    if company is None:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found in registry.")
    return company.model_dump()


@router.get("/documents")
def list_documents(
    ticker: str | None = None,
    document_type: str | None = None,
    financial_year: str | None = None,
    status: str | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    idx: IndiaResearchIndex = Depends(research_index),
):
    docs = idx.documents
    if ticker:
        t = ticker.strip().upper()
        docs = [d for d in docs if d.ticker.upper() == t]
    if document_type:
        docs = [d for d in docs if d.document_type == document_type]
    if financial_year:
        fy = financial_year.strip().upper()
        docs = [d for d in docs if d.financial_year.upper() == fy]
    if status:
        docs = [d for d in docs if d.extraction_status == status]
    total = len(docs)
    page = docs[offset : offset + limit]
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "documents": [d.model_dump() for d in page],
    }


@router.get("/documents/{document_id}")
def get_document(document_id: str, idx: IndiaResearchIndex = Depends(research_index)):
    doc = idx.doc_by_id.get(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Document '{document_id}' not found.")
    return doc.model_dump()


@router.get("/documents/{document_id}/sections")
def get_document_sections(document_id: str, idx: IndiaResearchIndex = Depends(research_index)):
    if document_id not in idx.doc_by_id:
        raise HTTPException(status_code=404, detail=f"Document '{document_id}' not found.")
    sections: dict[str, dict] = {}
    for c in idx.chunks:
        if c.document_id != document_id:
            continue
        sec = sections.setdefault(
            c.section,
            {
                "section": c.section,
                "chunk_count": 0,
                "table_count": 0,
                "page_start": c.page_start,
                "page_end": c.page_end,
            },
        )
        sec["chunk_count"] += 1
        if c.chunk_type == "table":
            sec["table_count"] += 1
        if c.page_start is not None:
            sec["page_start"] = (
                c.page_start if sec["page_start"] is None else min(sec["page_start"], c.page_start)
            )
        if c.page_end is not None:
            sec["page_end"] = (
                c.page_end if sec["page_end"] is None else max(sec["page_end"], c.page_end)
            )
    return {"document_id": document_id, "sections": list(sections.values())}


@router.get("/chunks/{chunk_id}")
def get_chunk(chunk_id: str, idx: IndiaResearchIndex = Depends(research_index)):
    chunk = idx.chunk_by_id.get(chunk_id)
    if chunk is None:
        raise HTTPException(status_code=404, detail=f"Chunk '{chunk_id}' not found.")
    doc = idx.doc_by_id.get(chunk.document_id)
    return {
        "chunk": chunk.model_dump(),
        "document": doc.model_dump() if doc else None,
    }


@router.get("/status")
def corpus_status(idx: IndiaResearchIndex = Depends(research_index)):
    failed = [
        {
            "document_id": d.document_id,
            "ticker": d.ticker,
            "status": d.extraction_status,
            "reason": d.failure_reason,
            "source_url": d.source_url,
        }
        for d in idx.documents
        if d.extraction_status
        in {"failed_download", "failed_extraction", "inaccessible", "pending_manual_url"}
    ]
    return {
        "phase": "phase-1-india-evidence-intelligence",
        "zero_cost_compliant": True,
        "hosted_llm_enabled": False,
        "companies_registered": len(load_companies()),
        "documents_in_manifest": len(idx.documents),
        "chunks_indexed": len(idx.chunks),
        "failed_or_pending_documents": len(failed),
        "failures": failed,
        "index_manifest": idx.index_manifest.model_dump() if idx.index_manifest else None,
    }


@router.post("/search", response_model=ResearchSearchResponse)
def search_filings(
    request: ResearchSearchRequest, idx: IndiaResearchIndex = Depends(research_index)
):
    return idx.search(request)
