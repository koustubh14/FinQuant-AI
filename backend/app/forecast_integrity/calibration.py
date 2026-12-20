"""Zero-leakage prediction interval calibration: residual_sqrt_h, empirical quantile & split conformal."""

import math

import numpy as np

from app.forecast_integrity.metrics import interval_score


def wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score 95% confidence interval for empirical coverage probability."""
    if n <= 0:
        return 0.0, 1.0
    p = successes / n
    denom = 1.0 + (z**2) / n
    center = (p + (z**2) / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + (z**2) / (4.0 * n)) / n) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def conformal_quantile(abs_errors: np.ndarray, alpha: float) -> float:
    """Finite-sample split-conformal quantile: ceil((n+1)*(1-alpha))/n empirical quantile."""
    e = np.sort(np.asarray(abs_errors, dtype=float))
    n = len(e)
    if n == 0:
        return 0.0
    k = math.ceil((n + 1) * (1.0 - alpha))
    k = max(1, min(k, n))
    return float(e[k - 1])


def compare_calibration_methods(
    actual: np.ndarray,
    predicted: np.ndarray,
    sqrt_h_l80: np.ndarray,
    sqrt_h_u80: np.ndarray,
    sqrt_h_l95: np.ndarray,
    sqrt_h_u95: np.ndarray,
    *,
    min_calib: int = 15,
    floor_positive: bool = True,
) -> list[dict]:
    """Compare 3 interval calibration methods strictly without future leakage.

    For every origin ``i >= min_calib``, empirical-quantile and split-conformal intervals
    use ONLY errors realized BEFORE origin ``i`` (rolling/expanding prior errors).
    """
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    errors = a - p
    n = len(a)
    results: list[dict] = []

    def _summarize(name: str, act_s, l80, u80, l95, u95, note: str) -> dict:
        m = len(act_s)
        if m == 0:
            return {"method": name, "n": 0, "note": "Insufficient calibration sample."}
        hits80 = int(np.sum((act_s >= l80) & (act_s <= u80)))
        hits95 = int(np.sum((act_s >= l95) & (act_s <= u95)))
        ci80 = wilson_ci(hits80, m)
        ci95 = wilson_ci(hits95, m)
        return {
            "method": name,
            "n": m,
            "coverage_80": round(hits80 / m, 4),
            "coverage_80_ci_95": list(ci80),
            "coverage_95": round(hits95 / m, 4),
            "coverage_95_ci_95": list(ci95),
            "avg_width_80": round(float(np.mean(u80 - l80)), 6),
            "avg_width_95": round(float(np.mean(u95 - l95)), 6),
            "interval_score_80": round(interval_score(act_s, l80, u80, 0.20), 6),
            "interval_score_95": round(interval_score(act_s, l95, u95, 0.05), 6),
            "note": note,
        }

    # 1. Existing residual sqrt(h)-scaled intervals
    results.append(
        _summarize(
            "residual_sqrt_h",
            a,
            np.asarray(sqrt_h_l80),
            np.asarray(sqrt_h_u80),
            np.asarray(sqrt_h_l95),
            np.asarray(sqrt_h_u95),
            "Parametric Gaussian residual std scaled by sqrt(h) from training residuals.",
        )
    )

    if n <= min_calib + 5:
        for nm in ("empirical_quantile", "split_conformal"):
            results.append(
                {
                    "method": nm,
                    "n": 0,
                    "note": f"Need > {min_calib + 5} out-of-sample origins for leak-free temporal calibration.",
                }
            )
        return results

    # 2. Horizon-specific empirical residual quantiles (prior realized errors only!)
    eq_l80, eq_u80, eq_l95, eq_u95 = [], [], [], []
    sc_l80, sc_u80, sc_l95, sc_u95 = [], [], [], []
    eval_a = a[min_calib:]
    for i in range(min_calib, n):
        past_err = errors[:i]  # STRICTLY past realized errors!
        q10, q90 = np.quantile(past_err, [0.10, 0.90])
        q025, q975 = np.quantile(past_err, [0.025, 0.975])
        lo80, hi80 = p[i] + q10, p[i] + q90
        lo95, hi95 = p[i] + q025, p[i] + q975
        if floor_positive:
            lo80, lo95 = max(1e-6, lo80), max(1e-6, lo95)
        eq_l80.append(lo80)
        eq_u80.append(hi80)
        eq_l95.append(lo95)
        eq_u95.append(hi95)

        abs_past = np.abs(past_err)
        c80 = conformal_quantile(abs_past, 0.20)
        c95 = conformal_quantile(abs_past, 0.05)
        slo80, shi80 = p[i] - c80, p[i] + c80
        slo95, shi95 = p[i] - c95, p[i] + c95
        if floor_positive:
            slo80, slo95 = max(1e-6, slo80), max(1e-6, slo95)
        sc_l80.append(slo80)
        sc_u80.append(shi80)
        sc_l95.append(slo95)
        sc_u95.append(shi95)

    results.append(
        _summarize(
            "empirical_quantile",
            eval_a,
            np.asarray(eq_l80),
            np.asarray(eq_u80),
            np.asarray(eq_l95),
            np.asarray(eq_u95),
            f"Asymmetric horizon-specific residual quantiles calibrated strictly on prior {min_calib}+ errors.",
        )
    )
    results.append(
        _summarize(
            "split_conformal",
            eval_a,
            np.asarray(sc_l80),
            np.asarray(sc_u80),
            np.asarray(sc_l95),
            np.asarray(sc_u95),
            f"Finite-sample split-conformal symmetric band calibrated strictly on prior {min_calib}+ |errors|.",
        )
    )
    return results
