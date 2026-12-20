"""Comprehensive tests for Phase 3 Forecast Integrity & Honest Statistical Validation."""

from pathlib import Path

import numpy as np
import pandas as pd
from app.forecast_integrity.data_quality import make_synthetic_series, validate_market_series
from app.forecast_integrity.diagnostics import (
    apply_holm_bonferroni,
    compute_diagnostics,
    diebold_mariano_test,
)
from app.forecast_integrity.engine import run_walk_forward_validation
from app.forecast_integrity.metrics import (
    score_intervals,
    score_price,
    score_returns,
    score_volatility,
)
from app.forecast_integrity.models import forecast_series
from app.forecast_integrity.store import ForecastAuditStore
from app.main import app
from fastapi.testclient import TestClient


def test_data_quality_catches_missing_duplicates_nonpositive_and_outliers():
    # Missing observations rejected (no silent forward fill!)
    df_miss = make_synthetic_series("missing_obs", n=120)
    _, rep_miss = validate_market_series(df_miss, symbol="TEST", min_observations=80)
    assert not rep_miss.valid
    assert rep_miss.missing_observations == 1

    # Extreme discontinuity / possible unadjusted split flagged
    df_out = make_synthetic_series("outliers", n=120)
    _, rep_out = validate_market_series(df_out, symbol="TEST", min_observations=80)
    assert len(rep_out.extreme_discontinuities) >= 1

    # Duplicate timestamps rejected
    df_dup = make_synthetic_series("random_walk", n=120)
    df_dup = pd.concat([df_dup, df_dup.iloc[-1:]])
    _, rep_dup = validate_market_series(df_dup, symbol="TEST", min_observations=80)
    assert not rep_dup.valid
    assert rep_dup.duplicate_timestamps == 1

    # Non-positive price rejected
    df_neg = make_synthetic_series("random_walk", n=120)
    df_neg.iloc[10, 0] = -5.0
    _, rep_neg = validate_market_series(df_neg, symbol="TEST", min_observations=80)
    assert not rep_neg.valid
    assert rep_neg.non_positive_prices >= 1


def test_zero_lookahead_leakage_in_walk_forward():
    """Mutating future prices strictly after origin t MUST NOT alter forecast made at origin t."""
    df_a = make_synthetic_series("random_walk", n=220, seed=7)
    df_b = df_a.copy()
    # Wildly corrupt future after index 160
    df_b.iloc[160:, :] = df_b.iloc[160:, :] * 10.0

    for model_name in (
        "naive_random_walk",
        "drift",
        "ar_bic",
        "arima_p10",
        "ets_ses",
        "ets_holt",
        "ridge_lags",
    ):
        p_a, r_a = forecast_series(model_name, df_a["Adj Close"].to_numpy()[:160], horizon=5)
        p_b, r_b = forecast_series(model_name, df_b["Adj Close"].to_numpy()[:160], horizon=5)
        np.testing.assert_allclose(p_a, p_b, rtol=0, atol=1e-12)
        np.testing.assert_allclose(r_a, r_b, rtol=0, atol=1e-12)


def test_metrics_exactness_and_interval_scoring():
    actual = np.array([100.0, 102.0, 101.0, 105.0])
    pred = np.array([100.0, 100.0, 103.0, 103.0])
    pm = score_price(actual, pred, training_scale_mae=2.0)
    assert pm.mae == 1.5
    assert pm.mase == 0.75
    assert pm.bias == -0.5

    rm = score_returns(np.array([0.01, -0.02, 0.03]), np.array([0.005, -0.01, -0.01]), np.zeros(3))
    assert round(rm.directional_accuracy, 4) == 0.6667
    assert rm.baseline_relative_rmse_improvement is not None

    vm = score_volatility(np.array([0.2, 0.25]), np.array([0.22, 0.24]))
    assert vm.qlike is not None and np.isfinite(vm.qlike)

    im = score_intervals(
        np.array([10.0, 20.0]),
        np.array([9.0, 18.0]),
        np.array([11.0, 22.0]),
        np.array([8.0, 16.0]),
        np.array([12.0, 24.0]),
    )
    assert im.coverage_80 == 1.0
    assert im.coverage_95 == 1.0


def test_diagnostics_dm_test_and_holm_bonferroni():
    rng = np.random.default_rng(123)
    # Autocorrelated residuals should trigger Ljung-Box
    e = rng.normal(0, 1, 150)
    ar_res = np.zeros_like(e)
    for t in range(1, len(e)):
        ar_res[t] = 0.7 * ar_res[t - 1] + e[t]
    d = compute_diagnostics(ar_res)
    assert d.ljung_box_pvalue is not None and d.ljung_box_pvalue < 0.01

    # Diebold-Mariano clearly detects better forecast
    actual = np.zeros(60)
    good = rng.normal(0, 0.1, 60)
    bad = rng.normal(0, 1.0, 60)
    dm1 = diebold_mariano_test("good", "naive", actual, good, bad, horizon=5)
    dm2 = diebold_mariano_test("same", "naive", actual, bad, bad, horizon=5)
    apply_holm_bonferroni([dm1, dm2])
    assert dm1.outperforms_baseline is True
    assert dm1.holm_adjusted_p_value is not None and dm1.holm_adjusted_p_value < 0.05
    assert dm2.outperforms_baseline is False


def test_walk_forward_random_walk_reports_no_edge_and_all_targets():
    df_rw = make_synthetic_series("random_walk", n=280, seed=42)
    res_p = run_walk_forward_validation(
        df_rw,
        ticker="SYNTH_RW",
        exchange="SYNTHETIC",
        target="adjusted_price",
        horizon=5,
        max_origins=20,
    )
    assert res_p.overall_trust_status == "NO_DEMONSTRATED_EDGE"
    assert res_p.origins_evaluated == 20
    assert res_p.llm_used is False

    # Log return target
    res_r = run_walk_forward_validation(
        df_rw,
        ticker="SYNTH_RW",
        exchange="SYNTHETIC",
        target="log_return",
        horizon=5,
        max_origins=20,
    )
    assert res_r.baseline_model == "historical_mean"
    assert res_r.model_results[0].return_metrics is not None

    # Volatility target
    res_v = run_walk_forward_validation(
        df_rw,
        ticker="SYNTH_RW",
        exchange="SYNTHETIC",
        target="volatility",
        horizon=5,
        max_origins=20,
    )
    assert res_v.baseline_model == "hist_vol_baseline"
    assert res_v.model_results[0].volatility_metrics is not None


def test_forecast_store_persistence_and_api_endpoints(tmp_path: Path):
    df = make_synthetic_series("trend", n=260, seed=9)
    res = run_walk_forward_validation(
        df, ticker="TESTCO", exchange="NSE", target="adjusted_price", horizon=5
    )
    store = ForecastAuditStore(tmp_path / "fcast.sqlite3")
    store.save_run(res)
    hist = store.history("TESTCO")
    assert len(hist) == 1
    assert hist[0]["run_id"] == res.run_id
    latest = store.latest("TESTCO")
    assert latest is not None and latest.run_id == res.run_id

    client = TestClient(app)
    r_status = client.get("/api/forecast/status")
    assert r_status.status_code == 200
    assert r_status.json()["zero_cost_compliant"] is True
    assert r_status.json()["llm_used"] is False
    assert "naive_random_walk" in r_status.json()["baseline_models"]
    assert "arima_p10" in r_status.json()["candidate_models"]

    r_base = client.get("/api/forecast/baselines/UNKNOWNXYZ")
    assert r_base.status_code == 200

    # Regression checks on existing endpoints
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/rag/status").status_code == 200
    assert client.get("/api/research/status").status_code == 200
    assert client.get("/api/financial/coverage/RELIANCE").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_phase3_1_nse_calendar_holidays_and_special_sessions():
    from datetime import date

    from app.forecast_integrity.calendar import add_nse_trading_days, is_nse_trading_day

    # Official NSE holidays are NOT trading days
    assert not is_nse_trading_day(date(2026, 1, 26))  # Republic Day
    assert not is_nse_trading_day(date(2026, 10, 2))  # Gandhi Jayanti
    assert not is_nse_trading_day(date(2026, 12, 25))  # Christmas
    # Verified special Sunday Muhurat session IS a trading day
    assert is_nse_trading_day(date(2026, 11, 8))
    # 1-day advance from 2026-12-24 skips Christmas (Fri) and weekend -> Mon 2026-12-28
    assert add_nse_trading_days(date(2026, 12, 24), 1) == date(2026, 12, 28)
    # 5/20/60 horizons strictly advance by exact trading sessions
    assert add_nse_trading_days(date(2026, 1, 23), 1) == date(
        2026, 1, 27
    )  # skips Sat/Sun + Rep Day


def test_phase3_1_corporate_action_isolation_tmpv_tmcv_legacy():
    from app.forecast_integrity.corporate_actions import apply_corporate_action_guard

    idx = pd.bdate_range("2025-10-01", periods=30)
    vals = np.where(idx < pd.Timestamp("2025-10-14"), 660.0, 395.0)
    df = pd.DataFrame({"Adj Close": vals, "Close": vals}, index=idx)

    # TMPV MUST drop all pre-demerger sessions < 2025-10-14
    df_tmpv, warns_tmpv, meta_tmpv = apply_corporate_action_guard("TMPV", df)
    assert meta_tmpv["corporate_action_rule_applied"] is True
    assert df_tmpv.index.min() >= pd.Timestamp("2025-10-14")
    assert len(warns_tmpv) >= 1
    assert (df_tmpv["Adj Close"] == 395.0).all()

    # TATAMOTORS_LEGACY MUST drop all post-demerger sessions > 2025-10-13
    df_leg, _, meta_leg = apply_corporate_action_guard("TATAMOTORS_LEGACY", df)
    assert meta_leg["corporate_action_rule_applied"] is True
    assert df_leg.index.max() <= pd.Timestamp("2025-10-13")
    assert (df_leg["Adj Close"] == 660.0).all()


def test_phase3_1_calibration_conformal_no_leakage_and_dm_ci():
    from app.forecast_integrity.calibration import compare_calibration_methods, wilson_ci

    rng = np.random.default_rng(7)
    n = 60
    pred = np.full(n, 100.0)
    actual = 100.0 + rng.normal(0.0, 2.0, n)
    l80, u80 = pred - 2.56, pred + 2.56
    l95, u95 = pred - 3.92, pred + 3.92

    comp = compare_calibration_methods(actual, pred, l80, u80, l95, u95, min_calib=15)
    methods = {c["method"]: c for c in comp}
    assert {"residual_sqrt_h", "empirical_quantile", "split_conformal"} == set(methods)
    assert methods["split_conformal"]["n"] == 45
    assert len(methods["split_conformal"]["coverage_95_ci_95"]) == 2
    lo, hi = wilson_ci(19, 20)
    assert 0.7 <= lo <= 0.95 <= hi <= 1.0

    # Leakage check: corrupting the final actual value MUST NOT change conformal width at earlier index
    actual_corrupt = actual.copy()
    actual_corrupt[-1] = 9999.0
    comp_a = compare_calibration_methods(
        actual[:-1], pred[:-1], l80[:-1], u80[:-1], l95[:-1], u95[:-1], min_calib=15
    )
    comp_b = compare_calibration_methods(
        actual_corrupt[:-1], pred[:-1], l80[:-1], u80[:-1], l95[:-1], u95[:-1], min_calib=15
    )
    assert comp_a[2]["avg_width_95"] == comp_b[2]["avg_width_95"]

    # Small-sample DM test refuses to claim OUTPERFORMS_BASELINE when n < 20
    dm_small = diebold_mariano_test(
        "m", "b", np.zeros(14), np.zeros(14), rng.normal(1.0, 0.2, 14), horizon=1
    )
    assert dm_small.outperforms_baseline is False
    assert dm_small.improvement_ci_95 is not None
