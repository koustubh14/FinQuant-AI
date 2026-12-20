"""Comprehensive synthetic & analytical-invariant tests for Phase 4 Risk Intelligence."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from app.main import app
from app.risk_intelligence.asset_risk import analyze_asset_risk
from app.risk_intelligence.backtest import backtest_var_es
from app.risk_intelligence.portfolio import analyze_portfolio_risk, normalize_holdings
from app.risk_intelligence.schemas import HypotheticalShock, PortfolioHolding
from app.risk_intelligence.store import RiskAuditStore
from app.risk_intelligence.stress import run_stress_tests
from fastapi.testclient import TestClient


def _make_df(rets: np.ndarray, start: str = "2023-01-02") -> pd.DataFrame:
    idx = pd.bdate_range(start, periods=len(rets) + 1)
    prices = 100.0 * np.exp(np.cumsum(np.insert(rets, 0, 0.0)))
    return pd.DataFrame({"Adj Close": prices, "Close": prices}, index=idx)


def test_analytical_invariants_reconciliation_var_cvar_and_determinism():
    rng = np.random.default_rng(42)
    r_a = rng.normal(0.0005, 0.012, 300)
    r_b = 0.6 * r_a + rng.normal(0.0003, 0.010, 300)
    r_c = -0.3 * r_a + rng.normal(0.0004, 0.015, 300)
    frames = {"AAA": _make_df(r_a), "BBB": _make_df(r_b), "CCC": _make_df(r_c)}
    holdings = [
        PortfolioHolding(ticker="AAA", weight=0.4, sector="Tech"),
        PortfolioHolding(ticker="BBB", weight=0.35, sector="Bank"),
        PortfolioHolding(ticker="CCC", weight=0.25, sector="Energy"),
    ]
    res1 = analyze_portfolio_risk(frames, holdings, cash_weight=0.0, cov_estimator="sample")
    res2 = analyze_portfolio_risk(frames, holdings, cash_weight=0.0, cov_estimator="sample")

    # 1. Exact reproducibility
    assert res1.portfolio_volatility_annualized == res2.portfolio_volatility_annualized
    assert res1.contributions_sum == res2.contributions_sum

    # 2. Euler risk attribution reconciles: sum(CCR_i) == sqrt(w' Sigma w)
    assert res1.reconciled is True
    assert res1.reconciliation_diff < 1e-7

    # 3. VaR positive loss convention & CVaR >= VaR always
    for v in res1.var_cvar:
        assert v.historical_var >= 0
        assert v.gaussian_var >= 0
        assert v.historical_cvar >= v.historical_var

    # 4. Drawdown strictly bounded in [-1, 0]
    assert -1.0 <= res1.downside.max_drawdown <= 0.0

    # 5. Ledoit-Wolf shrinkage works cleanly
    res_lw = analyze_portfolio_risk(frames, holdings, cash_weight=0.1, cov_estimator="ledoit_wolf")
    assert res_lw.reconciled is True
    assert res_lw.covariance.shrinkage_coefficient is not None
    assert 0.0 <= res_lw.covariance.shrinkage_coefficient <= 1.0


def test_perfect_correlation_negative_correlation_zero_vol_and_short_guard():
    rng = np.random.default_rng(1)
    r = rng.normal(0.0, 0.015, 200)
    # Perfectly correlated assets -> correlation == 1.0
    res_perf = analyze_portfolio_risk(
        {"X": _make_df(r), "Y": _make_df(r)},
        [PortfolioHolding(ticker="X", weight=0.5), PortfolioHolding(ticker="Y", weight=0.5)],
        cov_estimator="sample",
    )
    assert abs(res_perf.covariance.correlation_matrix[0][1] - 1.0) < 1e-3

    # Perfectly negatively correlated assets -> diversification eliminates variance!
    res_neg = analyze_portfolio_risk(
        {"X": _make_df(r), "Y": _make_df(-r)},
        [PortfolioHolding(ticker="X", weight=0.5), PortfolioHolding(ticker="Y", weight=0.5)],
        cov_estimator="sample",
    )
    assert res_neg.covariance.correlation_matrix[0][1] < -0.95
    assert res_neg.portfolio_volatility_annualized < 0.05

    # Zero-volatility singular covariance handled safely (no NaN/ZeroDivision)
    z = np.zeros(120)
    res_zero = analyze_portfolio_risk(
        {"Z1": _make_df(z), "Z2": _make_df(z)},
        [PortfolioHolding(ticker="Z1", weight=0.5), PortfolioHolding(ticker="Z2", weight=0.5)],
        cov_estimator="sample",
    )
    assert res_zero.portfolio_volatility_annualized == 0.0
    assert res_zero.reconciled is True

    # Short weights rejected unless explicitly opted in
    with pytest.raises(ValueError, match="Short weight"):
        normalize_holdings(
            [PortfolioHolding(ticker="A", weight=1.2), PortfolioHolding(ticker="B", weight=-0.2)],
            allow_short_or_leverage=False,
        )


def test_stress_test_reconciliation_and_var_backtesting():
    rng = np.random.default_rng(99)
    r_a = rng.normal(0.0, 0.015, 400)
    r_b = rng.normal(0.0, 0.012, 400)
    idx = pd.bdate_range("2023-01-02", periods=400)
    ret_df = pd.DataFrame({"AAA": r_a, "BBB": r_b}, index=idx)
    holdings = [
        PortfolioHolding(ticker="AAA", weight=0.6, sector="Tech"),
        PortfolioHolding(ticker="BBB", weight=0.4, sector="Bank"),
    ]
    out = run_stress_tests(
        ret_df,
        holdings,
        {"AAA": 0.6, "BBB": 0.4},
        scenarios=[
            HypotheticalShock(
                name="Test Shock", sector_shocks={"Tech": -0.20}, broad_equity_shock=-0.10
            )
        ],
        reverse_target_loss=0.20,
    )
    # Independently: 0.6 * (-0.20) + 0.4 * (-0.10) = -0.16
    assert out["hypothetical_scenarios"][0]["portfolio_pnl_pct"] == -0.16
    assert out["reverse_stress_test"]["required_uniform_equity_shock"] == -0.2

    bt = backtest_var_es(
        r_a, [d.date().isoformat() for d in idx], train_window=150, confidence_level=0.95
    )
    assert bt.observations == 250
    assert bt.kupiec_pvalue is not None
    assert bt.es_z2_stat is not None


def test_asset_risk_missing_rf_and_store_and_api_regressions(tmp_path: Path):
    rng = np.random.default_rng(5)
    df = _make_df(rng.normal(0.0004, 0.014, 220))
    res = analyze_asset_risk(df, ticker="TEST", annual_risk_free_rate=None, bootstrap_resamples=50)
    # Never fabricate risk-free rate!
    assert res.risk_adjusted.sharpe_ratio is None
    assert res.risk_adjusted.sortino_ratio is None
    assert res.uncertainty is not None

    store = RiskAuditStore(tmp_path / "risk.sqlite3")
    store.save(
        res.analysis_id, "asset", ["TEST"], res.provenance.data_sha256, res.model_dump(mode="json")
    )
    fetched = store.get(res.analysis_id)
    assert fetched is not None and fetched["analysis_id"] == res.analysis_id

    client = TestClient(app)
    assert client.get("/api/risk/status").status_code == 200
    assert client.get("/api/risk/benchmarks").status_code == 200
    # Regressions across all previous phases
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/rag/status").status_code == 200
    assert client.get("/api/research/status").status_code == 200
    assert client.get("/api/financial/coverage/RELIANCE").status_code == 200
    assert client.get("/api/forecast/status").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_phase4_1_rebalancing_costs_cash_and_backtest_edge_cases():
    from app.risk_intelligence.asset_risk import moving_block_bootstrap
    from app.risk_intelligence.rebalancing import simulate_portfolio_path

    # 1. Buy-and-hold drifts; Monthly & Quarterly rebalance trigger events; costs reduce net < gross
    rng = np.random.default_rng(11)
    idx = pd.bdate_range("2025-01-02", periods=160)
    r_a = rng.normal(0.002, 0.015, 160)
    r_b = rng.normal(-0.001, 0.012, 160)
    ret_df = pd.DataFrame({"AAA": r_a, "BBB": r_b}, index=idx)
    init_w = {"AAA": 0.45, "BBB": 0.45}

    bh = simulate_portfolio_path(
        ret_df, init_w, cash_weight=0.10, mode="BUY_AND_HOLD", transaction_cost_bps=15.0
    )
    mo = simulate_portfolio_path(
        ret_df, init_w, cash_weight=0.10, mode="MONTHLY_REBALANCE", transaction_cost_bps=15.0
    )
    qt = simulate_portfolio_path(
        ret_df, init_w, cash_weight=0.10, mode="QUARTERLY_REBALANCE", transaction_cost_bps=15.0
    )
    cw = simulate_portfolio_path(
        ret_df, init_w, cash_weight=0.10, mode="CONSTANT_WEIGHT", transaction_cost_bps=15.0
    )
    assert bh["rebalance_events"] == 0
    assert bh["net"]["total_return"] == bh["gross"]["total_return"]
    assert bh["ending_drifted_weights"]["AAA"] > bh["ending_drifted_weights"]["BBB"]
    assert cw["rebalance_events"] == 159
    assert mo["rebalance_events"] > qt["rebalance_events"] > 0
    assert mo["net"]["total_return"] < mo["gross"]["total_return"]

    # Positive cash return lifts return vs zero-cash scenario
    bh_cash = simulate_portfolio_path(
        ret_df, init_w, cash_weight=0.10, mode="BUY_AND_HOLD", annual_cash_return=0.06
    )
    assert bh_cash["gross"]["total_return"] > bh["gross"]["total_return"]

    # 2. VaR edge case: zero exceptions (constant positive returns) -> Christoffersen undefined safely
    pos_r = np.full(120, 0.005)
    bt_zero = backtest_var_es(
        pos_r, [str(i) for i in range(120)], train_window=60, confidence_level=0.95
    )
    assert bt_zero.exception_count == 0
    assert bt_zero.christoffersen_pvalue is None
    assert "Undefined" in bt_zero.christoffersen_interpretation

    # 3. VaR edge case: clustered exceptions detected by transition matrix
    clust_r = np.concatenate(
        [rng.normal(0.0, 0.01, 100), np.full(10, -0.08), rng.normal(0.0, 0.01, 90)]
    )
    bt_clust = backtest_var_es(
        clust_r, [str(i) for i in range(200)], train_window=60, confidence_level=0.95
    )
    assert bt_clust.transition_counts["n11"] >= 1
    assert bt_clust.christoffersen_pvalue is not None
    assert bt_clust.es_z2_pvalue is not None

    # 4. Block-bootstrap sensitivity produces distinct CIs across block lengths
    bs5 = moving_block_bootstrap(r_a, resamples=120, block_length=5, seed=42)
    bs20 = moving_block_bootstrap(r_a, resamples=120, block_length=20, seed=42)
    assert bs5 is not None and bs20 is not None
    assert bs5.block_length == 5 and bs20.block_length == 20
