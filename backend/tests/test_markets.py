"""Unit and API tests for lightweight /api/markets/* endpoints (mocked provider, zero network)."""

from datetime import datetime, timedelta

from app.main import app
from app.markets.api import get_market_cache, get_market_provider
from app.markets.cache import InMemoryTTLCache
from app.markets.provider import IST, MarketDataProvider, compute_freshness, resolve_symbol
from app.markets.schemas import (
    HistoryRange,
    MarketHistoryPoint,
    MarketHistoryResponse,
    MarketQuote,
    MarketSearchResult,
)
from fastapi.testclient import TestClient


class _MockProvider(MarketDataProvider):
    provider_name = "mock_test_provider"
    commercial_use_licensed = False

    def __init__(self, fail_symbol: str | None = None):
        self.fail_symbol = fail_symbol
        self.calls = 0

    def fetch_quote(self, raw_symbol: str) -> MarketQuote:
        self.calls += 1
        sym, ys, name, exch, is_idx = resolve_symbol(raw_symbol)
        if self.fail_symbol and sym == self.fail_symbol:
            return MarketQuote(
                symbol=sym,
                yahoo_symbol=ys,
                name=name,
                exchange=exch,
                is_index=is_idx,
                provider=self.provider_name,
                freshness="Unavailable",
                commercial_use_licensed=False,
                error="Simulated upstream timeout",
            )
        base = 1000.0 if not is_idx else 24000.0
        pct = 1.5 if sym in {"RELIANCE", "NIFTY50"} else (-0.8 if sym == "TCS" else 0.4)
        return MarketQuote(
            symbol=sym,
            yahoo_symbol=ys,
            name=name,
            exchange=exch,
            sector=None if is_idx else "Energy" if sym == "RELIANCE" else "IT",
            is_index=is_idx,
            price=round(base * (1 + pct / 100), 2),
            previous_close=base,
            daily_change=round(base * pct / 100, 2),
            daily_change_pct=pct,
            return_1w_pct=2.1,
            return_1m_pct=4.5,
            return_3m_pct=6.2,
            volume=1500000.0 if not is_idx else None,
            sparkline=[base, base * 1.005, base * (1 + pct / 100)],
            as_of_ist=datetime.now(IST).isoformat(),
            provider=self.provider_name,
            freshness="End-of-day",
            commercial_use_licensed=False,
        )

    def fetch_history(self, raw_symbol: str, range_key: HistoryRange) -> MarketHistoryResponse:
        sym, ys, name, exch, _ = resolve_symbol(raw_symbol)
        return MarketHistoryResponse(
            symbol=sym,
            yahoo_symbol=ys,
            name=name,
            exchange=exch,
            range=range_key,
            interval="1d",
            is_intraday=False,
            supported_ranges=["1W", "1M", "3M", "6M", "1Y"],
            points=[
                MarketHistoryPoint(
                    date="2026-12-18", open=100, high=102, low=99, close=101, volume=1000
                ),
                MarketHistoryPoint(
                    date="2026-12-19", open=101, high=103, low=100, close=102, volume=1200
                ),
            ],
            as_of_ist=datetime.now(IST).isoformat(),
            freshness="End-of-day",
            provider=self.provider_name,
            commercial_use_licensed=False,
        )

    def search(self, query: str) -> list[MarketSearchResult]:
        return [
            MarketSearchResult(
                symbol="RELIANCE",
                yahoo_symbol="RELIANCE.NS",
                name="Reliance Industries Limited",
                exchange="NSE/BSE",
                sector="Energy & Conglomerate",
                in_research_corpus=True,
                provider=self.provider_name,
            )
        ]


def test_symbol_resolution_and_demerger_identity():
    assert resolve_symbol("NIFTY50")[:2] == ("NIFTY50", "^NSEI")
    assert resolve_symbol("SENSEX")[:2] == ("SENSEX", "^BSESN")
    assert resolve_symbol("NIFTYBANK")[:2] == ("NIFTYBANK", "^NSEBANK")
    assert resolve_symbol("INDIAVIX")[:2] == ("INDIAVIX", "^INDIAVIX")
    assert resolve_symbol("RELIANCE")[:2] == ("RELIANCE", "RELIANCE.NS")
    assert resolve_symbol("TMPV")[:2] == ("TMPV", "TMPV.NS")
    assert resolve_symbol("TMCV")[:2] == ("TMCV", "TMCV.NS")
    assert resolve_symbol("INFY.BO")[3] == "BSE"


def test_freshness_computed_from_observation_timestamp():
    now = datetime(2026, 12, 21, 16, 0, tzinfo=IST)  # Mon after market close
    assert (
        compute_freshness(datetime(2026, 12, 21, 15, 30, tzinfo=IST), now_ist=now) == "End-of-day"
    )
    assert (
        compute_freshness(
            datetime(2026, 12, 21, 11, 0, tzinfo=IST),
            now_ist=datetime(2026, 12, 21, 11, 15, tzinfo=IST),
        )
        == "Delayed"
    )
    assert compute_freshness(now - timedelta(days=6), now_ist=now) == "Historical"
    assert compute_freshness(now - timedelta(days=30), now_ist=now) == "Stale"
    assert compute_freshness(None, now_ist=now) == "Unavailable"


def test_markets_overview_partial_failure_and_cache():
    mock = _MockProvider(fail_symbol="TCS")
    cache = InMemoryTTLCache()
    app.dependency_overrides[get_market_provider] = lambda: mock
    app.dependency_overrides[get_market_cache] = lambda: cache
    try:
        c = TestClient(app)
        r1 = c.get("/api/markets/overview")
        assert r1.status_code == 200
        assert "s-maxage=60" in r1.headers.get("cache-control", "")
        assert r1.headers.get("x-content-type-options") == "nosniff"
        body = r1.json()
        assert body["commercial_use_licensed"] is False
        assert body["cache_status"] == "miss"
        assert len(body["indices"]) == 4
        assert len(body["equities"]) == 6
        assert any(f["symbol"] == "TCS" for f in body["partial_failures"])
        assert body["tracked_universe_summary"]["unavailable"] == 1
        assert "Tracked universe" in body["tracked_universe_summary"]["label"]

        calls_after_first = mock.calls
        r2 = c.get("/api/markets/overview")
        assert r2.status_code == 200
        assert r2.json()["cache_status"] == "hit"
        assert mock.calls == calls_after_first
    finally:
        app.dependency_overrides.clear()


def test_markets_history_movers_search_and_ready():
    mock = _MockProvider()
    cache = InMemoryTTLCache()
    app.dependency_overrides[get_market_provider] = lambda: mock
    app.dependency_overrides[get_market_cache] = lambda: cache
    try:
        c = TestClient(app)
        rh = c.get("/api/markets/history/RELIANCE?range=1M")
        assert rh.status_code == 200
        assert rh.json()["is_intraday"] is False
        assert len(rh.json()["points"]) == 2

        # Reject invalid intraday 1D claim
        assert c.get("/api/markets/history/RELIANCE?range=1D").status_code == 422

        rm = c.get("/api/markets/movers")
        assert rm.status_code == 200
        assert rm.json()["volume_available"] is True
        assert rm.json()["gainers"][0]["symbol"] == "RELIANCE"
        assert rm.json()["decliners"][0]["symbol"] == "TCS"

        rs = c.get("/api/markets/search?q=reliance")
        assert rs.status_code == 200
        assert rs.json()["results"][0]["in_research_corpus"] is True

        rr = c.get("/api/ready")
        assert rr.status_code == 200
        assert rr.json()["ready"] is True
    finally:
        app.dependency_overrides.clear()


def test_vercel_json_spa_deep_link_routing():
    import json
    from pathlib import Path

    cfg_path = Path(__file__).resolve().parents[2] / "vercel.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    # Confirm security master and other bundled data dirs remain included
    api_fn = cfg["services"]["api"]["functions"]["app/main.py"]
    assert api_fn["includeFiles"] == "app/*/data/**"

    # Service-scoped SPA fallback inside services.web (required by Vercel Services for Vite SPAs)
    web_svc = cfg["services"]["web"]
    assert web_svc["rewrites"] == [{"source": "/(.*)", "destination": "/index.html"}]

    rewrites = cfg["rewrites"]
    sources = [r["source"] for r in rewrites]
    by_source = {r["source"]: r["destination"] for r in rewrites}

    catch_all_idx = sources.index("/(.*)")
    assert catch_all_idx == len(rewrites) - 1, "SPA catch-all must be the final rewrite rule"
    assert by_source["/(.*)"] == {"service": "web"}

    # Backend API and docs routes must precede the catch-all with no /index.html top-level workaround
    for api_src in ("/api/:path*", "/docs", "/docs/:path*", "/redoc", "/openapi.json"):
        assert api_src in by_source, f"Missing backend rewrite for {api_src}"
        assert sources.index(api_src) < catch_all_idx
        assert by_source[api_src] == {"service": "api"}
    assert all(r["destination"].get("path") != "/index.html" for r in rewrites)
