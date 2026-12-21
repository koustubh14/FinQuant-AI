"""FastAPI router for scalable Indian NSE + BSE Security Master discovery."""

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.securities.schemas import (
    SecurityListResponse,
    SecuritySearchResponse,
    SecurityStatsResponse,
    SecuritySummary,
)
from app.securities.store import SecurityMasterStore

router = APIRouter(prefix="/api/securities", tags=["securities"])
CACHE_CONTROL_PUBLIC = "public, s-maxage=300, stale-while-revalidate=600"


@lru_cache
def get_security_store() -> SecurityMasterStore:
    return SecurityMasterStore()


@router.get("", response_model=SecurityListResponse)
def list_securities(
    response: Response,
    q: str | None = Query(default=None, max_length=80),
    exchange: str | None = Query(default="ALL", description="ALL, NSE, BSE, or BOTH"),
    segment: str | None = Query(default=None, description="MAINBOARD, SME, or ALL"),
    instrument_type: str | None = Query(default="ordinary_equity"),
    listing_status: str | None = Query(
        default="active", description="active, suspended, delisted, historical, inactive, or all"
    ),
    sector: str | None = Query(default=None, max_length=64),
    include_sme: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = Query(default=None),
    store: SecurityMasterStore = Depends(get_security_store),
):
    response.headers["Cache-Control"] = CACHE_CONTROL_PUBLIC
    return store.list_securities(
        q=q,
        exchange=exchange,
        segment=segment,
        instrument_type=instrument_type,
        listing_status=listing_status,
        sector=sector,
        include_sme=include_sme,
        limit=limit,
        cursor=cursor,
    )


@router.get("/search", response_model=SecuritySearchResponse)
def search_securities(
    response: Response,
    q: str = Query(min_length=1, max_length=80),
    exchange: str | None = Query(default="ALL"),
    segment: str | None = Query(default=None),
    include_sme: bool = Query(default=True),
    include_historical: bool = Query(default=True),
    limit: int = Query(default=20, ge=1, le=50),
    store: SecurityMasterStore = Depends(get_security_store),
):
    response.headers["Cache-Control"] = CACHE_CONTROL_PUBLIC
    results, total = store.search(
        q,
        limit=limit,
        exchange=exchange,
        segment=segment,
        include_sme=include_sme,
        include_historical=include_historical,
    )
    meta = store.snapshot.metadata if store.snapshot else None
    return SecuritySearchResponse(
        query=q.strip(),
        results=results,
        total_matching=total,
        snapshot_version=meta.snapshot_version if meta else "unknown",
    )


@router.get("/stats", response_model=SecurityStatsResponse)
def securities_stats(
    response: Response,
    store: SecurityMasterStore = Depends(get_security_store),
):
    response.headers["Cache-Control"] = CACHE_CONTROL_PUBLIC
    return store.get_stats()


@router.get("/by-symbol/{symbol}", response_model=SecuritySummary)
def security_by_symbol(
    symbol: str,
    response: Response,
    exchange: str | None = Query(default=None, description="Optional NSE or BSE preference"),
    store: SecurityMasterStore = Depends(get_security_store),
):
    response.headers["Cache-Control"] = CACHE_CONTROL_PUBLIC
    hit = store.get_by_symbol(symbol, exchange=exchange)
    if hit is None:
        raise HTTPException(status_code=404, detail=f"Security not found for symbol: {symbol}")
    return hit


@router.get("/{security_id}", response_model=SecuritySummary)
def security_by_id(
    security_id: str,
    response: Response,
    store: SecurityMasterStore = Depends(get_security_store),
):
    response.headers["Cache-Control"] = CACHE_CONTROL_PUBLIC
    hit = store.get_by_id(security_id)
    if hit is None:
        raise HTTPException(status_code=404, detail=f"Security ID not found: {security_id}")
    return hit
