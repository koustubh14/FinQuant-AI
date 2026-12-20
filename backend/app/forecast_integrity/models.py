"""Baseline and lightweight CPU-only statistical forecasting models (pure NumPy/SciPy/sklearn).

Every model hyperparameter and preprocessing step is fitted strictly on the supplied
training slice ``train`` — zero future information can ever enter training.
"""

import numpy as np
from scipy.optimize import minimize, minimize_scalar
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

BASELINE_MODELS: dict[str, str] = {
    "naive_random_walk": "Last observed value carried flat across the forecast horizon (central equity benchmark).",
    "historical_mean": "Mean of observed training values (zero-mean/historical-mean return benchmark).",
    "drift": "Random walk with linear drift estimated strictly from training endpoints.",
    "seasonal_naive": "Value from one seasonal cycle earlier (only enabled when periodicity is justified).",
    "hist_vol_baseline": "Trailing 20-session realized annualized volatility baseline.",
}

CANDIDATE_MODELS: dict[str, str] = {
    "ar_bic": "AutoReg AR(p) with lag order p in {1..5} selected strictly via training BIC.",
    "arima_p10": "Differenced ARIMA(p,1,0) with AR order p in {1..4} selected strictly via training BIC.",
    "ets_ses": "Simple Exponential Smoothing (SES); alpha optimized strictly on training SSE.",
    "ets_holt": "Holt Linear Trend (ETS); alpha and beta optimized strictly on training SSE.",
    "ridge_lags": "Ridge(alpha=10) on 5 lagged log returns with train-only StandardScaler.",
    "ewma_vol": "RiskMetrics EWMA variance/volatility model (lambda=0.94) for volatility target.",
}

ALL_MODELS = {**BASELINE_MODELS, **CANDIDATE_MODELS}


def _fit_ar_bic(series: np.ndarray, max_p: int = 5) -> tuple[int, float, np.ndarray]:
    """Fit AR(p) via OLS with lag p chosen strictly on training BIC."""
    n = len(series)
    best_bic = np.inf
    best_p = 1
    best_intercept = float(np.mean(series))
    best_phi = np.array([0.0])
    for p in range(1, min(max_p, max(2, n // 10)) + 1):
        y = series[p:]
        x = np.column_stack([np.ones(len(y))] + [series[p - k - 1 : n - k - 1] for k in range(p)])
        try:
            beta, *_ = np.linalg.lstsq(x, y, rcond=None)
        except np.linalg.LinAlgError:
            continue
        resid = y - x @ beta
        rss = float(np.sum(resid**2))
        m = len(y)
        sigma2 = max(rss / m, 1e-12)
        bic = m * np.log(sigma2) + (p + 1) * np.log(m)
        if bic < best_bic:
            best_bic = bic
            best_p = p
            best_intercept = float(beta[0])
            best_phi = beta[1:]
    return best_p, best_intercept, best_phi


def _forecast_ar(series: np.ndarray, horizon: int, max_p: int = 5) -> tuple[np.ndarray, np.ndarray]:
    p, intercept, phi = _fit_ar_bic(series, max_p=max_p)
    # In-sample 1-step residuals for residual-based interval estimation (train only)
    n = len(series)
    y = series[p:]
    x = np.column_stack([np.ones(len(y))] + [series[p - k - 1 : n - k - 1] for k in range(p)])
    beta = np.concatenate([[intercept], phi])
    resid = y - x @ beta

    hist = list(series[-p:])
    preds: list[float] = []
    for _ in range(horizon):
        nxt = intercept + float(np.dot(phi, hist[-p:][::-1]))
        hist.append(nxt)
        preds.append(nxt)
    return np.asarray(preds, dtype=float), resid


def _ses_residuals(series: np.ndarray, alpha: float) -> tuple[float, np.ndarray]:
    level = float(series[0])
    resids = np.empty(len(series) - 1, dtype=float)
    for t in range(1, len(series)):
        resids[t - 1] = series[t] - level
        level = alpha * series[t] + (1.0 - alpha) * level
    return level, resids


def _holt_residuals(
    series: np.ndarray, alpha: float, beta: float
) -> tuple[float, float, np.ndarray]:
    level = float(series[0])
    trend = float(series[1] - series[0]) if len(series) > 1 else 0.0
    resids = np.empty(len(series) - 1, dtype=float)
    for t in range(1, len(series)):
        pred = level + trend
        resids[t - 1] = series[t] - pred
        new_level = alpha * series[t] + (1.0 - alpha) * pred
        trend = beta * (new_level - level) + (1.0 - beta) * trend
        level = new_level
    return level, trend, resids


def forecast_series(
    model_name: str,
    train: np.ndarray,
    horizon: int,
    *,
    target: str = "adjusted_price",
    seasonal_period: int | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(horizon_forecasts, train_1step_residuals)`` strictly from ``train``."""
    train = np.asarray(train, dtype=float)
    if len(train) < 30 or horizon < 1 or not np.isfinite(train).all():
        raise ValueError("Need >=30 finite training points and positive horizon.")

    if model_name == "naive_random_walk":
        preds = np.repeat(train[-1], horizon)
        resid = np.diff(train)
        return preds, resid

    if model_name == "historical_mean":
        mean_val = 0.0 if target == "log_return" else float(np.mean(train))
        # Use training mean for level/vol, zero or training mean for returns
        if target == "log_return":
            mean_val = float(np.mean(train))
        preds = np.repeat(mean_val, horizon)
        resid = train - mean_val
        return preds, resid

    if model_name == "drift":
        slope = float((train[-1] - train[0]) / max(len(train) - 1, 1))
        preds = np.array([train[-1] + slope * (h + 1) for h in range(horizon)], dtype=float)
        resid = np.diff(train) - slope
        return preds, resid

    if model_name == "seasonal_naive":
        if seasonal_period is None or seasonal_period < 2 or seasonal_period >= len(train):
            raise ValueError("seasonal_naive requires a justified seasonal_period < len(train).")
        sp = seasonal_period
        preds = np.array([train[-(sp - (h % sp))] for h in range(horizon)], dtype=float)
        resid = train[sp:] - train[:-sp]
        return preds, resid

    if model_name == "ar_bic":
        return _forecast_ar(train, horizon, max_p=5)

    if model_name == "arima_p10":
        diffs = np.diff(train)
        diff_preds, resid = _forecast_ar(diffs, horizon, max_p=4)
        preds = train[-1] + np.cumsum(diff_preds)
        return preds, resid

    if model_name == "ets_ses":
        res = minimize_scalar(
            lambda a: float(np.sum(_ses_residuals(train, a)[1] ** 2)),
            bounds=(0.05, 0.99),
            method="bounded",
        )
        alpha = float(res.x)
        level, resid = _ses_residuals(train, alpha)
        return np.repeat(level, horizon), resid

    if model_name == "ets_holt":

        def sse(params: np.ndarray) -> float:
            a, b = float(params[0]), float(params[1])
            return float(np.sum(_holt_residuals(train, a, b)[2] ** 2))

        res = minimize(
            sse, x0=np.array([0.4, 0.1]), bounds=[(0.05, 0.99), (0.01, 0.5)], method="L-BFGS-B"
        )
        a, b = float(res.x[0]), float(res.x[1])
        level, trend, resid = _holt_residuals(train, a, b)
        preds = np.array([level + trend * (h + 1) for h in range(horizon)], dtype=float)
        return preds, resid

    if model_name == "ridge_lags":
        if target == "adjusted_price":
            if (train <= 0).any():
                raise ValueError("Price series must be strictly positive for ridge_lags.")
            rets = np.diff(np.log(train))
        else:
            rets = train
        lags = 5
        if len(rets) <= lags + 10:
            raise ValueError("Insufficient observations for ridge_lags.")
        x = np.array([rets[t - lags : t] for t in range(lags, len(rets))])
        y = rets[lags:]
        pipe = make_pipeline(StandardScaler(), Ridge(alpha=10.0))
        pipe.fit(x, y)
        resid_r = y - pipe.predict(x)
        recent = list(rets[-lags:])
        r_preds = []
        for _ in range(horizon):
            r = float(pipe.predict(np.array(recent[-lags:]).reshape(1, -1))[0])
            recent.append(r)
            r_preds.append(r)
        if target == "adjusted_price":
            vals = train[-1] * np.exp(np.cumsum(r_preds))
            # Approximate price-unit residuals for interval calibration
            price_resid = train[lags + 1 :] * resid_r
            return vals, price_resid
        return np.asarray(r_preds, dtype=float), resid_r

    if model_name == "hist_vol_baseline":
        win = min(20, len(train))
        val = max(float(np.mean(train[-win:])), 1e-6)
        resid = train[win:] - pd_roll_mean(train, win)[:-1]
        return np.repeat(val, horizon), resid

    if model_name == "ewma_vol":
        lam = 0.94
        var = float(np.var(train[: min(20, len(train))]))
        var = max(var, 1e-8)
        preds_hist = []
        for v in train:
            preds_hist.append(np.sqrt(var))
            var = lam * var + (1.0 - lam) * (v**2)
        resid = train - np.asarray(preds_hist)
        return np.repeat(max(float(np.sqrt(var)), 1e-6), horizon), resid

    raise ValueError(f"Unknown model: {model_name}")


def pd_roll_mean(arr: np.ndarray, window: int) -> np.ndarray:
    cs = np.cumsum(np.insert(arr, 0, 0.0))
    return (cs[window:] - cs[:-window]) / float(window)
