"""Robust evaluation metric library for price, return, volatility, and interval forecasts."""

import numpy as np

from app.forecast_integrity.schemas import (
    IntervalMetrics,
    PriceMetrics,
    ReturnMetrics,
    VolatilityMetrics,
)


def _safe_float(v: float) -> float | None:
    return float(v) if np.isfinite(v) else None


def score_price(
    actual: np.ndarray,
    predicted: np.ndarray,
    training_scale_mae: float,
) -> PriceMetrics:
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    err = p - a
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err**2)))
    bias = float(np.mean(err))
    denom = np.abs(a) + np.abs(p)
    valid = denom > 1e-9
    smape = float(np.mean(200.0 * np.abs(err[valid]) / denom[valid])) if valid.any() else None
    mase = float(mae / training_scale_mae) if training_scale_mae > 1e-12 else None
    return PriceMetrics(
        n=int(len(a)),
        mae=round(mae, 6),
        rmse=round(rmse, 6),
        smape=round(smape, 4) if smape is not None else None,
        mase=round(mase, 4) if mase is not None else None,
        bias=round(bias, 6),
    )


def score_returns(
    actual: np.ndarray,
    predicted: np.ndarray,
    baseline_predicted: np.ndarray | None = None,
) -> ReturnMetrics:
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    err = p - a
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err**2)))
    mean_err = float(np.mean(err))
    # Count exact non-zero sign matches; flat zero predictions get 0 credit on non-zero moves
    dir_acc = float(np.mean(np.sign(a) == np.sign(p)))
    rel_imp = None
    if baseline_predicted is not None:
        b = np.asarray(baseline_predicted, dtype=float)
        b_rmse = float(np.sqrt(np.mean((b - a) ** 2)))
        if b_rmse > 1e-12:
            rel_imp = float((b_rmse - rmse) / b_rmse * 100.0)
    return ReturnMetrics(
        n=int(len(a)),
        mae=round(mae, 6),
        rmse=round(rmse, 6),
        directional_accuracy=round(dir_acc, 4),
        mean_error=round(mean_err, 6),
        baseline_relative_rmse_improvement=round(rel_imp, 4) if rel_imp is not None else None,
    )


def score_volatility(actual: np.ndarray, predicted: np.ndarray) -> VolatilityMetrics:
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    err = p - a
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err**2)))
    # Patton (2011) QLIKE loss on variance (strictly positive inputs only)
    pos = (a > 1e-9) & (p > 1e-9)
    if pos.any():
        var_a = a[pos] ** 2
        var_p = p[pos] ** 2
        qlike = float(np.mean(np.log(var_p) + (var_a / var_p)))
    else:
        qlike = None
    return VolatilityMetrics(
        n=int(len(a)),
        mae=round(mae, 6),
        rmse=round(rmse, 6),
        qlike=round(qlike, 6) if qlike is not None else None,
    )


def interval_score(actual: np.ndarray, lower: np.ndarray, upper: np.ndarray, alpha: float) -> float:
    """Gneiting & Raftery (2007) proper interval score (lower is better)."""
    width = upper - lower
    below = (lower - actual) * (actual < lower)
    above = (actual - upper) * (actual > upper)
    return float(np.mean(width + (2.0 / alpha) * (below + above)))


def score_intervals(
    actual: np.ndarray,
    lower_80: np.ndarray,
    upper_80: np.ndarray,
    lower_95: np.ndarray,
    upper_95: np.ndarray,
) -> IntervalMetrics:
    a = np.asarray(actual, dtype=float)
    l80, u80 = np.asarray(lower_80, dtype=float), np.asarray(upper_80, dtype=float)
    l95, u95 = np.asarray(lower_95, dtype=float), np.asarray(upper_95, dtype=float)
    cov80 = float(np.mean((a >= l80) & (a <= u80)))
    cov95 = float(np.mean((a >= l95) & (a <= u95)))
    w80 = float(np.mean(u80 - l80))
    w95 = float(np.mean(u95 - l95))
    is80 = interval_score(a, l80, u80, alpha=0.20)
    is95 = interval_score(a, l95, u95, alpha=0.05)

    notes = []
    if cov95 < 0.85:
        notes.append(f"Undercoverage at 95% (empirical={cov95:.2%}); intervals too narrow.")
    elif cov95 > 0.99:
        notes.append(f"Overcoverage at 95% (empirical={cov95:.2%}); intervals overly conservative.")
    else:
        notes.append(f"Empirically reasonable 95% coverage ({cov95:.2%}).")
    if cov80 < 0.65:
        notes.append(f"Undercoverage at 80% ({cov80:.2%}).")

    return IntervalMetrics(
        n=int(len(a)),
        coverage_80=round(cov80, 4),
        coverage_95=round(cov95, 4),
        avg_width_80=round(w80, 6),
        avg_width_95=round(w95, 6),
        interval_score_80=round(is80, 6),
        interval_score_95=round(is95, 6),
        calibration_note=" ".join(notes),
    )
