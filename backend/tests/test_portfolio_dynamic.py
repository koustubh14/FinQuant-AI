"""Tests for dynamic multi-holding portfolio risk endpoints and exchange-aware symbol resolution."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
from app.core.exceptions import AnalysisError
from app.main import app
from app.risk_intelligence.api import _to_yahoo, get_risk_provider
from fastapi.testclient import TestClient


def _make_fake_history(seed: int, n: int = 320) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2024-01-01", periods=n)
    rets = rng.normal(0.0005, 0.015, size=n)
    prices = 100.0 * np.cumprod(1.0 + rets)
    return pd.DataFrame(
        {
            "Open": prices,
            "High": prices * 1.01,
            "Low": prices * 0.99,
            "Close": prices,
            "Adj Close": prices,
            "Volume": np.full(n, 100_000.0),
        },
        index=idx,
    )


class FakeRiskProvider:
    def __init__(self, fail_symbols: set[str] | None = None) -> None:
        self.requested: list[str] = []
        self.fail_symbols = fail_symbols or set()

    def fetch(self, symbol: str, period: str, optional: bool = False):
        self.requested.append(symbol)
        if symbol in self.fail_symbols:
            raise AnalysisError(f"No history for {symbol}", "not_found", 404)
        seed = sum(ord(c) for c in symbol)
        return SimpleNamespace(history=_make_fake_history(seed))


def test_exchange_aware_symbol_resolution():
    assert _to_yahoo("ICICIBANK") == ("ICICIBANK.NS", "NSE")
    assert _to_yahoo("SBIN", "NSE") == ("SBIN.NS", "NSE")
    assert _to_yahoo("BHARTIARTL", "BSE") == ("BHARTIARTL.BO", "BSE")
    assert _to_yahoo("ITC.BO") == ("ITC.BO", "BSE")
    assert _to_yahoo("TMPV") == ("TMPV.NS", "NSE")


def test_dynamic_portfolio_2_10_and_30_holdings():
    client = TestClient(app)
    fake = FakeRiskProvider()
    app.dependency_overrides[get_risk_provider] = lambda: fake
    try:
        # 2 holdings (NOT default 4 stocks)
        h2 = [
            {"ticker": "ICICIBANK", "weight": 0.45, "exchange": "NSE"},
            {"ticker": "SBIN", "weight": 0.45, "exchange": "NSE"},
        ]
        r2 = client.post(
            "/api/risk/portfolio/analyze",
            json={"holdings": h2, "cash_weight": 0.10, "period": "2y"},
        )
        assert r2.status_code == 200
        body2 = r2.json()
        assert set(body2["normalized_weights"].keys()) == {"ICICIBANK", "SBIN"}
        assert "RELIANCE" not in body2["normalized_weights"]
        assert body2["reconciled"] is True

        # Ensure stress, validate, and compare-rebalancing all honor exact selected holdings
        rs = client.post(
            "/api/risk/portfolio/stress", json={"holdings": h2, "cash_weight": 0.10, "period": "2y"}
        )
        assert rs.status_code == 200
        rv = client.post(
            "/api/risk/portfolio/validate",
            json={"holdings": h2, "cash_weight": 0.10, "period": "2y", "train_window": 120},
        )
        assert rv.status_code == 200
        rrb = client.post(
            "/api/risk/portfolio/compare-rebalancing",
            json={"holdings": h2, "cash_weight": 0.10, "period": "2y"},
        )
        assert rrb.status_code == 200
        assert set(rrb.json()["tickers"]) == {"ICICIBANK", "SBIN"}

        # 10 holdings
        tickers10 = [
            "ICICIBANK",
            "SBIN",
            "BHARTIARTL",
            "LT",
            "ITC",
            "AXISBANK",
            "BAJFINANCE",
            "MARUTI",
            "SUNPHARMA",
            "TITAN",
        ]
        h10 = [{"ticker": t, "weight": 0.1, "exchange": "NSE"} for t in tickers10]
        r10 = client.post(
            "/api/risk/portfolio/analyze",
            json={"holdings": h10, "cash_weight": 0.0, "period": "2y"},
        )
        assert r10.status_code == 200
        assert len(r10.json()["normalized_weights"]) == 10

        # 30 holdings (max supported)
        h30 = [
            {"ticker": f"SYN{i:02d}.NS", "weight": 1.0 / 30.0, "exchange": "NSE"} for i in range(30)
        ]
        r30 = client.post(
            "/api/risk/portfolio/analyze",
            json={"holdings": h30, "cash_weight": 0.0, "period": "1y"},
        )
        assert r30.status_code == 200
        assert len(r30.json()["normalized_weights"]) == 30

        # 31 holdings rejected cleanly
        h31 = [
            {"ticker": f"SYN{i:02d}.NS", "weight": 1.0 / 31.0, "exchange": "NSE"} for i in range(31)
        ]
        assert (
            client.post(
                "/api/risk/portfolio/analyze",
                json={"holdings": h31, "cash_weight": 0.0, "period": "1y"},
            ).status_code
            == 422
        )
    finally:
        app.dependency_overrides.pop(get_risk_provider, None)


def test_unavailable_holding_reports_clear_error_without_fallback():
    client = TestClient(app)
    fake = FakeRiskProvider(fail_symbols={"BADTICKER99.NS"})
    app.dependency_overrides[get_risk_provider] = lambda: fake
    try:
        resp = client.post(
            "/api/risk/portfolio/analyze",
            json={
                "holdings": [
                    {"ticker": "ICICIBANK", "weight": 0.5, "exchange": "NSE"},
                    {"ticker": "BADTICKER99", "weight": 0.5, "exchange": "NSE"},
                ],
                "cash_weight": 0.0,
                "period": "1y",
            },
        )
        assert resp.status_code == 422
        assert "BADTICKER99" in resp.text
    finally:
        app.dependency_overrides.pop(get_risk_provider, None)
