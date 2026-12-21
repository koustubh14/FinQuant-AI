"""Lightweight FastAPI router for /api/markets/* with caching, timeouts, and partial failures."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.markets.cache import CacheBackend, build_market_cache
from app.markets.provider import (
    DEV_NOTICE,
    INDEX_DEFINITIONS,
    IST,
    MarketDataProvider,
    YahooDevProvider,
)
from app.markets.schemas import (
    HistoryRange,
    MarketHistoryResponse,
    MarketMoversResponse,
    MarketOverviewResponse,
    MarketQuote,
    MarketQuotesResponse,
    MarketSearchResponse,
    PartialFailure,
    TrackedUniverseSummary,
)
from app.research.registry import load_companies

router = APIRouter(prefix="/api/markets", tags=["markets"])

CACHE_CONTROL_PUBLIC = "public, s-maxage=60, stale-while-revalidate=300"


@lru_cache
def get_market_provider() -> MarketDataProvider:
    return YahooDevProvider()


@lru_cache
def get_market_cache() -> CacheBackend:
    return build_market_cache()


def _active_tracked_symbols() -> list[str]:
    return [c.nse_symbol for c in load_companies() if c.is_active]


def _fetch_quotes_bounded(
    provider: MarketDataProvider,
    symbols: list[str],
    *,
    max_workers: int = 4,
    per_batch_timeout: float = 18.0,
) -> tuple[list[MarketQuote], list[PartialFailure]]:
    ordered: dict[str, MarketQuote] = {}
    failures: list[PartialFailure] = []
    if not symbols:
        return [], []
    with ThreadPoolExecutor(max_workers=min(max_workers, len(symbols))) as pool:
        future_map = {pool.submit(provider.fetch_quote, sym): sym for sym in symbols}
        try:
            for fut in as_completed(future_map, timeout=per_batch_timeout):
                sym = future_map[fut]
                try:
                    q = fut.result()
                    ordered[sym] = q
                    if q.error:
                        failures.append(PartialFailure(symbol=sym, error=q.error))
                except Exception as exc:
                    err = f"Fetch error: {type(exc).__name__}"
                    failures.append(PartialFailure(symbol=sym, error=err))
                    ordered[sym] = MarketQuote(
                        symbol=sym,
                        yahoo_symbol=sym,
                        name=sym,
                        exchange="NSE",
                        provider=provider.provider_name,
                        freshness="Unavailable",
                        commercial_use_licensed=provider.commercial_use_licensed,
                        error=err,
                    )
        except TimeoutError:
            for fut, sym in future_map.items():
                if sym not in ordered:
                    err = "Provider request timed out"
                    failures.append(PartialFailure(symbol=sym, error=err))
                    ordered[sym] = MarketQuote(
                        symbol=sym,
                        yahoo_symbol=sym,
                        name=sym,
                        exchange="NSE",
                        provider=provider.provider_name,
                        freshness="Unavailable",
                        commercial_use_licensed=provider.commercial_use_licensed,
                        error=err,
                    )
    return [ordered[s] for s in symbols if s in ordered], failures


def _build_universe_summary(equities: list[MarketQuote]) -> TrackedUniverseSummary:
    valid = [q for q in equities if q.daily_change_pct is not None and q.price is not None]
    adv = sum(1 for q in valid if (q.daily_change_pct or 0) > 0)
    dec = sum(1 for q in valid if (q.daily_change_pct or 0) < 0)
    unc = sum(1 for q in valid if (q.daily_change_pct or 0) == 0)
    unavail = len(equities) - len(valid)
    top_g = max(valid, key=lambda q: q.daily_change_pct or -1e9, default=None)
    top_d = min(valid, key=lambda q: q.daily_change_pct or 1e9, default=None)
    latest_ts = max((q.as_of_ist for q in equities if q.as_of_ist), default=None)
    return TrackedUniverseSummary(
        label=f"Tracked universe ({len(equities)} active securities)",
        tracked_count=len(equities),
        advancing=adv,
        declining=dec,
        unchanged=unc,
        unavailable=unavail,
        top_gainer=top_g,
        top_decliner=top_d,
        latest_as_of_ist=latest_ts,
    )


@router.get("/overview", response_model=MarketOverviewResponse)
def markets_overview(
    response: Response,
    provider: MarketDataProvider = Depends(get_market_provider),
    cache: CacheBackend = Depends(get_market_cache),
):
    response.headers["Cache-Control"] = CACHE_CONTROL_PUBLIC
    cache_key = "markets:overview:v1"
    cached = cache.get(cache_key)
    if cached is not None:
        return MarketOverviewResponse.model_validate({**cached, "cache_status": "hit"})

    index_syms = [d["symbol"] for d in INDEX_DEFINITIONS]
    equity_syms = _active_tracked_symbols()
    all_quotes, failures = _fetch_quotes_bounded(provider, index_syms + equity_syms)
    indices = all_quotes[: len(index_syms)]
    equities = all_quotes[len(index_syms) :]
    out = MarketOverviewResponse(
        indices=indices,
        equities=equities,
        tracked_universe_summary=_build_universe_summary(equities),
        provider=provider.provider_name,
        commercial_use_licensed=provider.commercial_use_licensed,
        development_notice=None if provider.commercial_use_licensed else DEV_NOTICE,
        generated_at_ist=datetime.now(IST).isoformat(),
        cache_status="miss",
        partial_failures=failures,
    )
    cache.set(cache_key, out.model_dump(mode="json"), ttl_seconds=60)
    return out


@router.get("/quotes", response_model=MarketQuotesResponse)
def markets_quotes(
    response: Response,
    symbols: str = Query(
        default=",".join(_active_tracked_symbols()),
        description="Comma-separated tickers (max 15)",
    ),
    provider: MarketDataProvider = Depends(get_market_provider),
    cache: CacheBackend = Depends(get_market_cache),
):
    response.headers["Cache-Control"] = CACHE_CONTROL_PUBLIC
    req_syms = [s.strip().upper() for s in symbols.split(",") if s.strip()][:15]
    if not req_syms:
        raise HTTPException(status_code=400, detail="Provide at least one symbol.")
    cache_key = f"markets:quotes:{','.join(sorted(req_syms))}"
    cached = cache.get(cache_key)
    if cached is not None:
        return MarketQuotesResponse.model_validate(cached)
    quotes, failures = _fetch_quotes_bounded(provider, req_syms)
    out = MarketQuotesResponse(
        quotes=quotes,
        provider=provider.provider_name,
        commercial_use_licensed=provider.commercial_use_licensed,
        generated_at_ist=datetime.now(IST).isoformat(),
        partial_failures=failures,
    )
    cache.set(cache_key, out.model_dump(mode="json"), ttl_seconds=60)
    return out


@router.get("/history/{symbol}", response_model=MarketHistoryResponse)
def markets_history(
    symbol: str,
    response: Response,
    range: HistoryRange = Query(default="3M"),
    exchange: str | None = Query(default=None, description="Optional NSE or BSE exchange override"),
    provider: MarketDataProvider = Depends(get_market_provider),
    cache: CacheBackend = Depends(get_market_cache),
):
    response.headers["Cache-Control"] = CACHE_CONTROL_PUBLIC
    sym_clean = symbol.strip().upper()
    if len(sym_clean) > 32:
        raise HTTPException(status_code=400, detail="Symbol too long.")
    exch_key = (exchange or "AUTO").strip().upper()
    cache_key = f"markets:history:{sym_clean}:{exch_key}:{range}"
    cached = cache.get(cache_key)
    if cached is not None:
        return MarketHistoryResponse.model_validate(cached)
    out = (
        provider.fetch_history(sym_clean, range, exchange=exchange)
        if exchange is not None
        else provider.fetch_history(sym_clean, range)
    )
    if out.points:
        cache.set(cache_key, out.model_dump(mode="json"), ttl_seconds=120)
    return out


@router.get("/search", response_model=MarketSearchResponse)
def markets_search(
    response: Response,
    q: str = Query(min_length=1, max_length=60),
    provider: MarketDataProvider = Depends(get_market_provider),
):
    response.headers["Cache-Control"] = CACHE_CONTROL_PUBLIC
    results = provider.search(q)
    return MarketSearchResponse(query=q.strip(), results=results)


@router.get("/movers", response_model=MarketMoversResponse)
def markets_movers(
    response: Response,
    provider: MarketDataProvider = Depends(get_market_provider),
    cache: CacheBackend = Depends(get_market_cache),
):
    response.headers["Cache-Control"] = CACHE_CONTROL_PUBLIC
    cache_key = "markets:movers:v1"
    cached = cache.get(cache_key)
    if cached is not None:
        return MarketMoversResponse.model_validate(cached)
    syms = _active_tracked_symbols()
    equities, failures = _fetch_quotes_bounded(provider, syms)
    valid = [q for q in equities if q.daily_change_pct is not None and q.price is not None]
    gainers = sorted(
        [q for q in valid if (q.daily_change_pct or 0) >= 0],
        key=lambda q: q.daily_change_pct or 0,
        reverse=True,
    )
    decliners = sorted(
        [q for q in valid if (q.daily_change_pct or 0) < 0],
        key=lambda q: q.daily_change_pct or 0,
    )
    vol_valid = [q for q in equities if q.volume is not None and q.volume > 0]
    most_active = sorted(vol_valid, key=lambda q: q.volume or 0, reverse=True)
    latest_ts = max((q.as_of_ist for q in equities if q.as_of_ist), default=None)
    out = MarketMoversResponse(
        label=f"Tracked universe ({len(equities)} active securities)",
        gainers=gainers,
        decliners=decliners,
        most_active=most_active,
        volume_available=len(vol_valid) > 0,
        as_of_ist=latest_ts,
        provider=provider.provider_name,
        commercial_use_licensed=provider.commercial_use_licensed,
        partial_failures=failures,
    )
    cache.set(cache_key, out.model_dump(mode="json"), ttl_seconds=60)
    return out
