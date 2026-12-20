"""Chronological walk-forward validation engine (expanding, rolling, untouched holdout).

Strict zero-look-ahead guarantee: at every origin ``t``, models, hyperparameters,
scalers, prediction intervals, AND market-regime labels see ONLY ``series[:t]``.
"""

import uuid
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from app.forecast_integrity.calendar import CALENDAR_VERSION, nse_future_dates
from app.forecast_integrity.calibration import compare_calibration_methods
from app.forecast_integrity.corporate_actions import apply_corporate_action_guard
from app.forecast_integrity.data_quality import validate_market_series
from app.forecast_integrity.diagnostics import (
    apply_holm_bonferroni,
    compute_diagnostics,
    diebold_mariano_test,
)
from app.forecast_integrity.metrics import (
    score_intervals,
    score_price,
    score_returns,
    score_volatility,
)
from app.forecast_integrity.models import (
    ALL_MODELS,
    BASELINE_MODELS,
    forecast_series,
)
from app.forecast_integrity.schemas import (
    ForecastOriginPoint,
    ForecastValidationResponse,
    LiveForecastPoint,
    ModelComparisonRow,
    ModelTrustStatus,
    RegimePerformance,
    TargetType,
    ValidationMode,
)

CODE_VERSION = "phase3.1-1.0.0"


def _classify_regime_point_in_time(prices_up_to_origin: np.ndarray) -> str:
    """Classify market regime using strictly past data up to the forecast origin."""
    if len(prices_up_to_origin) < 40:
        return "sideways"
    rets = np.diff(np.log(np.maximum(prices_up_to_origin, 1e-9)))
    recent_vol = float(np.std(rets[-20:], ddof=1)) if len(rets) >= 20 else float(np.std(rets))
    hist_vol = float(np.std(rets[:-20], ddof=1)) if len(rets) >= 40 else recent_vol
    if hist_vol > 1e-9 and recent_vol > 1.35 * hist_vol:
        return "high_vol"
    if hist_vol > 1e-9 and recent_vol < 0.70 * hist_vol:
        return "low_vol"
    cum_20 = float(np.sum(rets[-20:]))
    if cum_20 > 0.04:
        return "rising"
    if cum_20 < -0.04:
        return "falling"
    return "sideways"


def _build_target_series(prices: pd.Series, target: TargetType) -> pd.Series:
    if target == "adjusted_price":
        return prices.copy()
    log_rets = pd.Series(
        np.diff(np.log(prices.to_numpy())), index=prices.index[1:], name="log_return"
    )
    if target == "log_return":
        return log_rets
    # Realized 20-session annualized volatility (strictly trailing!)
    vol = log_rets.rolling(20).std(ddof=1) * np.sqrt(252.0)
    return vol.dropna().rename("volatility")


def _default_baseline_and_models(target: TargetType) -> tuple[str, list[str]]:
    if target == "adjusted_price":
        return "naive_random_walk", [
            "naive_random_walk",
            "drift",
            "historical_mean",
            "ar_bic",
            "arima_p10",
            "ets_ses",
            "ets_holt",
            "ridge_lags",
        ]
    if target == "log_return":
        return "historical_mean", [
            "historical_mean",
            "naive_random_walk",
            "ar_bic",
            "ridge_lags",
        ]
    return "hist_vol_baseline", [
        "hist_vol_baseline",
        "naive_random_walk",
        "ewma_vol",
        "ar_bic",
    ]


def _interval_bounds(
    point: float, resid: np.ndarray, step: int, target: TargetType
) -> tuple[float, float, float, float]:
    """Residual-based prediction interval calibrated strictly on training residuals."""
    r = resid[np.isfinite(resid)]
    sigma = float(np.std(r, ddof=1)) if len(r) >= 5 else abs(point) * 0.02
    # Scale uncertainty across horizon sqrt(h) for random-walk-like error growth
    scale = np.sqrt(max(1, step))
    z80, z95 = 1.2816, 1.96
    l80, u80 = point - z80 * sigma * scale, point + z80 * sigma * scale
    l95, u95 = point - z95 * sigma * scale, point + z95 * sigma * scale
    if target in {"adjusted_price", "volatility"}:
        l80, l95 = max(1e-6, l80), max(1e-6, l95)
    return float(l80), float(u80), float(l95), float(u95)


def run_walk_forward_validation(
    frame: pd.DataFrame,
    *,
    ticker: str,
    exchange: str = "NSE",
    provider: str = "yahoo_finance",
    target: TargetType = "adjusted_price",
    horizon: int = 5,
    validation_mode: ValidationMode = "expanding",
    rolling_window: int = 160,
    models: list[str] | None = None,
    seasonal_period: int | None = None,
    max_origins: int = 120,
) -> ForecastValidationResponse:
    """Execute strict chronological walk-forward validation with zero look-ahead."""
    run_id = f"FC-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()
    guarded_frame, ca_warnings, ca_meta = apply_corporate_action_guard(ticker, frame)
    prices, quality = validate_market_series(
        guarded_frame,
        symbol=ticker,
        exchange=exchange,
        provider=provider,
        min_observations=80,
    )
    baseline_name, default_models = _default_baseline_and_models(target)
    selected_models = list(dict.fromkeys([baseline_name] + (models if models else default_models)))
    # Filter seasonal_naive if no justified seasonal period provided
    if seasonal_period is None and "seasonal_naive" in selected_models:
        selected_models = [m for m in selected_models if m != "seasonal_naive"]
    selected_models = [m for m in selected_models if m in ALL_MODELS]

    if not quality.valid:
        return ForecastValidationResponse(
            run_id=run_id,
            code_version=CODE_VERSION,
            calendar_version=CALENDAR_VERSION,
            ticker=ticker,
            exchange=exchange,
            target=target,
            horizon=horizon,
            validation_mode=validation_mode,
            baseline_model=baseline_name,
            overall_trust_status="VALIDATION_FAILED",
            headline_conclusion="Market data validation failed; refusing to produce unreliable forecasts.",
            data_quality=quality,
            corporate_action_warnings=ca_warnings,
            corporate_action_metadata=ca_meta,
            limitations=quality.errors,
            generated_at=now_iso,
        )

    series = _build_target_series(prices, target)
    vals = series.to_numpy(dtype=float)
    dates = series.index.strftime("%Y-%m-%d").tolist()
    min_train = max(60, min(rolling_window, len(vals) // 2))
    step_stride = (
        max(1, (len(vals) - min_train - horizon) // max_origins)
        if len(vals) > min_train + horizon
        else 1
    )
    origins = list(range(min_train, len(vals) - horizon + 1, step_stride))[:max_origins]

    if len(origins) < 6:
        return ForecastValidationResponse(
            run_id=run_id,
            code_version=CODE_VERSION,
            ticker=ticker,
            exchange=exchange,
            target=target,
            horizon=horizon,
            validation_mode=validation_mode,
            baseline_model=baseline_name,
            overall_trust_status="INSUFFICIENT_DATA",
            headline_conclusion=(
                f"INSUFFICIENT_DATA: only {len(origins)} valid walk-forward origin(s) for "
                f"horizon={horizon} trading days (minimum 6 required)."
            ),
            data_quality=quality,
            origins_evaluated=len(origins),
            generated_at=now_iso,
        )

    split_idx = max(3, int(len(origins) * 0.6))
    buffers: dict[str, dict[str, list]] = {
        m: {
            k: [] for k in ("actual", "pred", "base", "l80", "u80", "l95", "u95", "regime", "resid")
        }
        for m in selected_models
    }
    sample_origins: list[ForecastOriginPoint] = []
    # Keep price history aligned for point-in-time regime classification
    price_aligned = prices.reindex(series.index).ffill().to_numpy(dtype=float)

    for i, origin in enumerate(origins):
        phase = "holdout" if (validation_mode == "holdout" or i >= split_idx) else "validation"
        start_idx = max(0, origin - rolling_window) if validation_mode == "rolling" else 0
        train_slice = vals[start_idx:origin]
        actual_val = float(vals[origin + horizon - 1])
        origin_date = dates[origin - 1]
        target_date = dates[origin + horizon - 1]
        regime = _classify_regime_point_in_time(price_aligned[:origin])

        base_preds, _ = forecast_series(
            baseline_name, train_slice, horizon, target=target, seasonal_period=seasonal_period
        )
        base_end = float(base_preds[-1])

        for m in selected_models:
            try:
                preds, train_resid = forecast_series(
                    m, train_slice, horizon, target=target, seasonal_period=seasonal_period
                )
                p_end = float(preds[-1])
                l80, u80, l95, u95 = _interval_bounds(p_end, train_resid, horizon, target)
            except Exception:
                continue
            b = buffers[m]
            b["actual"].append(actual_val)
            b["pred"].append(p_end)
            b["base"].append(base_end)
            b["l80"].append(l80)
            b["u80"].append(u80)
            b["l95"].append(l95)
            b["u95"].append(u95)
            b["regime"].append(regime)
            b["resid"].append(actual_val - p_end)

            if m in {baseline_name, selected_models[-1]} and len(sample_origins) < 48:
                sample_origins.append(
                    ForecastOriginPoint(
                        model=m,
                        origin_date=origin_date,
                        target_date=target_date,
                        horizon=horizon,
                        actual=round(actual_val, 6),
                        predicted=round(p_end, 6),
                        baseline_predicted=round(base_end, 6),
                        lower_80=round(l80, 6),
                        upper_80=round(u80, 6),
                        lower_95=round(l95, 6),
                        upper_95=round(u95, 6),
                        regime_at_origin=regime,
                        phase=phase,  # type: ignore[arg-type]
                    )
                )

    # Training naive 1-step MAE for MASE denominator
    train_scale_mae = float(np.mean(np.abs(np.diff(vals[: origins[0]]))))
    rows: list[ModelComparisonRow] = []
    candidate_dms = []

    for m in selected_models:
        b = buffers[m]
        if not b["actual"]:
            continue
        act = np.asarray(b["actual"], dtype=float)
        prd = np.asarray(b["pred"], dtype=float)
        bas = np.asarray(b["base"], dtype=float)
        resids = np.asarray(b["resid"], dtype=float)

        p_met = score_price(act, prd, train_scale_mae) if target == "adjusted_price" else None
        r_met = score_returns(act, prd, bas) if target == "log_return" else None
        v_met = score_volatility(act, prd) if target == "volatility" else None
        i_met = score_intervals(
            act,
            np.asarray(b["l80"]),
            np.asarray(b["u80"]),
            np.asarray(b["l95"]),
            np.asarray(b["u95"]),
        )
        diag = compute_diagnostics(resids)
        calib_comp = compare_calibration_methods(
            act,
            prd,
            np.asarray(b["l80"]),
            np.asarray(b["u80"]),
            np.asarray(b["l95"]),
            np.asarray(b["u95"]),
            floor_positive=(target in {"adjusted_price", "volatility"}),
        )

        # Regime breakdown (point-in-time labels only!)
        reg_rows: list[RegimePerformance] = []
        reg_arr = np.asarray(b["regime"])
        for reg_name in ("high_vol", "low_vol", "rising", "falling", "sideways"):
            mask = reg_arr == reg_name
            cnt = int(mask.sum())
            if cnt == 0:
                continue
            r_mae = float(np.mean(np.abs(prd[mask] - act[mask])))
            r_rmse = float(np.sqrt(np.mean((prd[mask] - act[mask]) ** 2)))
            b_rmse = float(np.sqrt(np.mean((bas[mask] - act[mask]) ** 2)))
            under = cnt < 15
            reg_rows.append(
                RegimePerformance(
                    regime=reg_name,
                    n=cnt,
                    mae=round(r_mae, 6),
                    rmse=round(r_rmse, 6),
                    baseline_rmse=round(b_rmse, 6),
                    underpowered=under,
                    note="Underpowered (n<15); do not generalize."
                    if under
                    else "Adequate regime sample.",
                )
            )

        is_base = m == baseline_name or m in BASELINE_MODELS
        dm = None
        if m != baseline_name:
            dm = diebold_mariano_test(
                m, baseline_name, act, prd, bas, horizon=horizon, loss="squared"
            )
            if m not in BASELINE_MODELS:
                candidate_dms.append(dm)

        rows.append(
            ModelComparisonRow(
                model=m,
                is_baseline=is_base,
                description=ALL_MODELS[m],
                trust_status="BASELINE_ONLY" if m == baseline_name else "NO_DEMONSTRATED_EDGE",
                price_metrics=p_met,
                return_metrics=r_met,
                volatility_metrics=v_met,
                interval_metrics=i_met,
                dm_test=dm,
                diagnostics=diag,
                calibration_comparison=calib_comp,
                regimes=reg_rows,
            )
        )

    # Multiple-comparison Holm-Bonferroni correction across candidate models
    apply_holm_bonferroni(candidate_dms)

    # Honest trust classification
    any_edge = False
    for row in rows:
        if row.model == baseline_name:
            row.trust_status = "BASELINE_ONLY"
        elif row.dm_test and row.dm_test.outperforms_baseline:
            row.trust_status = "OUTPERFORMS_BASELINE"
            any_edge = True
        else:
            row.trust_status = "NO_DEMONSTRATED_EDGE"

    overall: ModelTrustStatus = "OUTPERFORMS_BASELINE" if any_edge else "NO_DEMONSTRATED_EDGE"
    headline = (
        f"At least one candidate outperformed {baseline_name} after Holm-Bonferroni correction (p<0.05)."
        if any_edge
        else f"NO DEMONSTRATED FORECASTING EDGE vs {baseline_name} over {len(origins)} chronological origins (horizon={horizon} trading days)."
    )

    # Generate forward forecast using baseline (or best statistically validated model)
    best_model = baseline_name
    if any_edge:
        winners = [r for r in rows if r.trust_status == "OUTPERFORMS_BASELINE" and r.dm_test]
        if winners:
            best_model = max(winners, key=lambda r: r.dm_test.mean_loss_diff).model
    fwd_preds, fwd_resid = forecast_series(
        best_model, vals, horizon, target=target, seasonal_period=seasonal_period
    )
    future_dates = nse_future_dates(series.index[-1].date(), horizon)
    fwd_points = []
    for step_i, (dt, val) in enumerate(zip(future_dates, fwd_preds), start=1):
        l80, u80, l95, u95 = _interval_bounds(float(val), fwd_resid, step_i, target)
        fwd_points.append(
            LiveForecastPoint(
                step=step_i,
                target_date_estimate=dt.isoformat(),
                predicted=round(float(val), 6),
                lower_80=round(l80, 6),
                upper_80=round(u80, 6),
                lower_95=round(l95, 6),
                upper_95=round(u95, 6),
            )
        )

    return ForecastValidationResponse(
        run_id=run_id,
        code_version=CODE_VERSION,
        calendar_version=CALENDAR_VERSION,
        ticker=ticker,
        exchange=exchange,
        target=target,
        horizon=horizon,
        validation_mode=validation_mode,
        baseline_model=baseline_name,
        overall_trust_status=overall,
        headline_conclusion=headline,
        evaluation_start=dates[origins[0]],
        evaluation_end=dates[origins[-1] + horizon - 1],
        origins_evaluated=len(origins),
        holdout_origins=len(origins) - split_idx if validation_mode != "holdout" else len(origins),
        data_quality=quality,
        model_results=rows,
        sample_origins=sample_origins,
        forward_forecast=fwd_points,
        corporate_action_warnings=ca_warnings,
        corporate_action_metadata=ca_meta,
        sample_size_warning=(
            f"Small out-of-sample evaluation window ({len(origins)} origins < 100 target). "
            "Treat statistical significance and coverage estimates as provisional."
            if len(origins) < 100
            else None
        ),
        limitations=[
            "Forecast outputs are statistical research artifacts — NEVER actionable investment advice.",
            f"Target dates use offline NSE holiday calendar ({CALENDAR_VERSION}); 2027 dates beyond statutory holidays are projected.",
            "Prediction intervals are residual-based (not guaranteed finite-sample coverage during volatility shocks).",
            "Adjusted historical prices may be revised by Yahoo Finance; this is not exchange-certified tick data.",
            "Fundamental forecasts are kept strictly separate from market-price/return/volatility forecasts.",
        ],
        generated_at=now_iso,
        llm_used=False,
    )
