"""Statistical model diagnostics & Diebold-Mariano forecast comparison (pure NumPy/SciPy)."""

import numpy as np
from scipy import stats

from app.forecast_integrity.schemas import DiagnosticReport, DieboldMarianoResult


def compute_diagnostics(residuals: np.ndarray, *, max_lags: int = 10) -> DiagnosticReport:
    """Compute textbook residual diagnostics (ACF, Ljung-Box, ARCH-LM, variance ratio, CUSUM)."""
    r = np.asarray(residuals, dtype=float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n < 12:
        return DiagnosticReport(
            n=n,
            residual_mean=float(np.mean(r)) if n else 0.0,
            residual_std=float(np.std(r, ddof=1)) if n > 1 else 0.0,
            ljung_box_note="Insufficient residuals (<12) for Ljung-Box autocorrelation test.",
            stationarity_note="Insufficient observations for variance-ratio check.",
        )

    mean = float(np.mean(r))
    std = float(np.std(r, ddof=1))
    centered = r - mean
    denom = float(np.sum(centered**2))
    skew = float(stats.skew(r, bias=False)) if std > 1e-12 and n >= 3 else None
    kurt = float(stats.kurtosis(r, fisher=True, bias=False)) if std > 1e-12 and n >= 4 else None

    # ACF up to min(max_lags, n // 3)
    k_max = max(1, min(max_lags, n // 3))
    acf: dict[str, float] = {}
    acf_vals: list[float] = []
    if denom > 1e-15:
        for lag in range(1, k_max + 1):
            c = float(np.sum(centered[lag:] * centered[:-lag]) / denom)
            acf[str(lag)] = round(c, 4)
            acf_vals.append(c)

    # Ljung-Box Q-test
    lb_q = None
    lb_p = None
    lb_note = "Insufficient residual variance."
    if acf_vals:
        lb_q = float(n * (n + 2) * sum((c**2) / (n - (i + 1)) for i, c in enumerate(acf_vals)))
        lb_p = float(stats.chi2.sf(lb_q, df=len(acf_vals)))
        lb_note = (
            f"Significant residual autocorrelation detected (p={lb_p:.4f} < 0.05)."
            if lb_p < 0.05
            else f"No significant residual autocorrelation rejected (p={lb_p:.4f}). Not proof of white noise."
        )

    # Engle ARCH-LM test (lag=4) for conditional heteroskedasticity
    arch_stat = None
    arch_p = None
    hetero = None
    q_lags = min(4, max(1, n // 8))
    if n > q_lags + 10 and std > 1e-12:
        r2 = centered**2
        y = r2[q_lags:]
        x = np.column_stack(
            [np.ones(len(y))] + [r2[q_lags - k - 1 : n - k - 1] for k in range(q_lags)]
        )
        try:
            beta, *_ = np.linalg.lstsq(x, y, rcond=None)
            y_hat = x @ beta
            sst = float(np.sum((y - np.mean(y)) ** 2))
            if sst > 1e-18:
                r2_score = max(0.0, min(1.0, 1.0 - float(np.sum((y - y_hat) ** 2)) / sst))
                arch_stat = float(len(y) * r2_score)
                arch_p = float(stats.chi2.sf(arch_stat, df=q_lags))
                hetero = bool(arch_p < 0.05)
        except np.linalg.LinAlgError:
            pass

    # Lo-MacKinlay style Variance Ratio q=2 diagnostic (random-walk / unit-root indicator)
    vr2 = None
    if n >= 20 and std > 1e-12:
        v1 = float(np.var(r, ddof=1))
        r_sum2 = r[:-1] + r[1:]
        v2 = float(np.var(r_sum2, ddof=1))
        if v1 > 1e-18:
            vr2 = round(v2 / (2.0 * v1), 4)
    stat_note = (
        f"VR(2)={vr2} (near 1.0 consistent with martingale/random-walk increments; "
        "failure to reject non-stationarity is NOT proof of stationarity)."
        if vr2 is not None
        else "Variance ratio unavailable."
    )

    # CUSUM structural break / stability indicator (scaled Brown-Durbin-Evans style)
    cusum_max = None
    break_flag = False
    if std > 1e-12:
        cusum = np.cumsum(centered) / (std * np.sqrt(n))
        cusum_max = float(np.max(np.abs(cusum)))
        # 5% critical boundary for Brownian bridge sup is ~1.358
        break_flag = bool(cusum_max > 1.358)

    lag1_persist = acf_vals[0] if acf_vals else None

    return DiagnosticReport(
        n=n,
        residual_mean=round(mean, 6),
        residual_std=round(std, 6),
        residual_skewness=round(skew, 4) if skew is not None else None,
        residual_excess_kurtosis=round(kurt, 4) if kurt is not None else None,
        acf_lags=acf,
        ljung_box_q=round(lb_q, 4) if lb_q is not None else None,
        ljung_box_pvalue=round(lb_p, 4) if lb_p is not None else None,
        ljung_box_note=lb_note,
        arch_lm_stat=round(arch_stat, 4) if arch_stat is not None else None,
        arch_lm_pvalue=round(arch_p, 4) if arch_p is not None else None,
        heteroskedasticity_detected=hetero,
        variance_ratio_q2=vr2,
        stationarity_note=stat_note,
        cusum_max_abs=round(cusum_max, 4) if cusum_max is not None else None,
        structural_break_flag=break_flag,
        lag1_error_persistence=round(lag1_persist, 4) if lag1_persist is not None else None,
    )


def diebold_mariano_test(
    model_name: str,
    baseline_name: str,
    actual: np.ndarray,
    pred_model: np.ndarray,
    pred_baseline: np.ndarray,
    *,
    horizon: int = 1,
    loss: str = "squared",
) -> DieboldMarianoResult:
    """Diebold-Mariano test with Newey-West HAC variance & HLN finite-sample correction.

    Positive ``mean_loss_diff`` means baseline error > candidate error (candidate better).
    """
    a = np.asarray(actual, dtype=float)
    pm = np.asarray(pred_model, dtype=float)
    pb = np.asarray(pred_baseline, dtype=float)
    n = len(a)
    if loss == "absolute":
        d = np.abs(pb - a) - np.abs(pm - a)
    else:
        d = (pb - a) ** 2 - (pm - a) ** 2
    d_mean = float(np.mean(d))

    if n < 12:
        return DieboldMarianoResult(
            model=model_name,
            baseline=baseline_name,
            n=n,
            horizon=horizon,
            mean_loss_diff=round(d_mean, 8),
            assumptions_note=(
                f"Sample size n={n} < 12 is too small for reliable Diebold-Mariano inference."
            ),
        )

    dc = d - d_mean
    # Newey-West Bartlett HAC long-run variance for overlapping multi-step horizon h
    max_lag = max(0, min(horizon - 1, n // 4))
    gamma0 = float(np.dot(dc, dc) / n)
    var_d = gamma0
    for k in range(1, max_lag + 1):
        weight = 1.0 - k / (max_lag + 1.0)
        gammak = float(np.dot(dc[k:], dc[:-k]) / n)
        var_d += 2.0 * weight * gammak

    if var_d <= 1e-18:
        return DieboldMarianoResult(
            model=model_name,
            baseline=baseline_name,
            n=n,
            horizon=horizon,
            mean_loss_diff=round(d_mean, 8),
            assumptions_note="Zero loss-differential variance (identical forecasts or constant errors).",
        )

    se_d = float(np.sqrt(var_d / n))
    dm_raw = d_mean / se_d
    # Harvey-Leybourne-Newbold (1997) finite-sample adjustment
    h_eff = max(1, min(horizon, n // 2))
    hln_factor = float(np.sqrt(max(1e-6, (n + 1 - 2 * h_eff + h_eff * (h_eff - 1) / n) / n)))
    dm_hln = float(dm_raw * hln_factor)
    # 95% confidence interval for mean loss differential using HLN-adjusted HAC standard error
    t_crit = float(stats.t.ppf(0.975, df=n - 1))
    se_hln = se_d / max(hln_factor, 1e-6)
    ci_95 = [round(d_mean - t_crit * se_hln, 8), round(d_mean + t_crit * se_hln, 8)]
    # One-sided upper-tail p-value for H1: candidate beats baseline (d_mean > 0)
    p_val = float(stats.t.sf(dm_hln, df=n - 1))
    # Require n >= 20 to claim OUTPERFORMS_BASELINE (prevents small-sample false discoveries)
    adequate_n = n >= 20

    return DieboldMarianoResult(
        model=model_name,
        baseline=baseline_name,
        n=n,
        horizon=horizon,
        mean_loss_diff=round(d_mean, 8),
        improvement_ci_95=ci_95,
        dm_stat=round(dm_hln, 4),
        p_value=round(p_val, 4),
        statistically_significant=(adequate_n and p_val < 0.05),
        outperforms_baseline=(adequate_n and d_mean > 0 and p_val < 0.05),
        assumptions_note=(
            f"HLN-corrected DM test (HAC lag={max_lag}, loss={loss}, df={n - 1}, min_n=20). "
            + ("Sample size n<20 is underpowered for claiming edge. " if not adequate_n else "")
            + "Assumes covariance-stationary loss differentials; overlapping horizons inflate noise."
        ),
    )


def apply_holm_bonferroni(dm_results: list[DieboldMarianoResult]) -> None:
    """In-place Holm-Bonferroni step-down adjustment for multiple model comparisons."""
    indexed = [(i, r.p_value) for i, r in enumerate(dm_results) if r.p_value is not None]
    if not indexed:
        return
    m = len(indexed)
    indexed.sort(key=lambda x: x[1])
    running_max = 0.0
    for rank, (orig_idx, p) in enumerate(indexed):
        adj = min(1.0, (m - rank) * p)
        running_max = max(running_max, adj)
        r = dm_results[orig_idx]
        r.holm_adjusted_p_value = round(running_max, 4)
        r.statistically_significant = running_max < 0.05
        r.outperforms_baseline = r.mean_loss_diff > 0 and running_max < 0.05
