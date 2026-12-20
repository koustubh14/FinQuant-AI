"""Typed schemas for lightweight Indian equity market-data endpoints."""

from typing import Literal

from pydantic import BaseModel, Field

FreshnessState = Literal["Live", "Delayed", "End-of-day", "Historical", "Stale", "Unavailable"]
HistoryRange = Literal["1W", "1M", "3M", "6M", "1Y", "3Y", "5Y"]


class MarketQuote(BaseModel):
    symbol: str
    yahoo_symbol: str
    name: str
    exchange: str
    sector: str | None = None
    industry: str | None = None
    isin: str | None = None
    is_index: bool = False
    is_active: bool = True
    currency: str = "INR"
    price: float | None = None
    previous_close: float | None = None
    daily_change: float | None = None
    daily_change_pct: float | None = None
    return_1w_pct: float | None = None
    return_1m_pct: float | None = None
    return_3m_pct: float | None = None
    market_cap: float | None = None
    volume: float | None = None
    sparkline: list[float] = Field(default_factory=list)
    as_of_ist: str | None = None
    provider: str = "yahoo_dev_yfinance"
    freshness: FreshnessState = "Unavailable"
    commercial_use_licensed: bool = False
    official_ir_url: str | None = None
    corporate_action_note: str | None = None
    error: str | None = None


class TrackedUniverseSummary(BaseModel):
    label: str
    tracked_count: int
    advancing: int
    declining: int
    unchanged: int
    unavailable: int
    top_gainer: MarketQuote | None = None
    top_decliner: MarketQuote | None = None
    latest_as_of_ist: str | None = None


class PartialFailure(BaseModel):
    symbol: str
    error: str


class MarketOverviewResponse(BaseModel):
    indices: list[MarketQuote]
    equities: list[MarketQuote]
    tracked_universe_summary: TrackedUniverseSummary
    provider: str
    commercial_use_licensed: bool
    development_notice: str | None = None
    generated_at_ist: str
    cache_status: str = "miss"
    partial_failures: list[PartialFailure] = Field(default_factory=list)


class MarketQuotesResponse(BaseModel):
    quotes: list[MarketQuote]
    provider: str
    commercial_use_licensed: bool
    generated_at_ist: str
    partial_failures: list[PartialFailure] = Field(default_factory=list)


class MarketHistoryPoint(BaseModel):
    date: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float
    volume: float | None = None


class MarketHistoryResponse(BaseModel):
    symbol: str
    yahoo_symbol: str
    name: str
    exchange: str
    currency: str = "INR"
    range: HistoryRange
    interval: str = "1d"
    is_intraday: bool = False
    supported_ranges: list[HistoryRange] = Field(default_factory=list)
    points: list[MarketHistoryPoint] = Field(default_factory=list)
    as_of_ist: str | None = None
    freshness: FreshnessState = "Unavailable"
    provider: str
    commercial_use_licensed: bool
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None


class MarketSearchResult(BaseModel):
    symbol: str
    yahoo_symbol: str
    name: str
    exchange: str
    sector: str | None = None
    isin: str | None = None
    in_research_corpus: bool = False
    is_active: bool = True
    provider: str


class MarketSearchResponse(BaseModel):
    query: str
    results: list[MarketSearchResult]
    scope_note: str = (
        "Searches FinQuant's tracked Indian issuer registry first, then provider ticker lookup. "
        "Does not guarantee complete NSE/BSE coverage."
    )


class MarketMoversResponse(BaseModel):
    label: str
    gainers: list[MarketQuote]
    decliners: list[MarketQuote]
    most_active: list[MarketQuote]
    volume_available: bool
    as_of_ist: str | None = None
    provider: str
    commercial_use_licensed: bool
    partial_failures: list[PartialFailure] = Field(default_factory=list)
