"""Chronological VaR (Kupiec, Christoffersen, CC) & Expected Shortfall (Acerbi-Szekely Z2) backtesting."""

import numpy as np
from scipy import stats

from app.risk_intelligence.schemas import VaRBacktestResult, VaRMethod


def _safe_lr(num: float, den: float) -> float:
    if num <= 0 or den <= 0:
        return 0.0
    return float(max(0.0, -2.0 * np.log(num / den)))


def _estimate_var_es_1d(
    train_r: np.ndarray,
    alpha: float,
    method: VaRMethod,
) -> tuple[float, float]:
    """Return ``(var_loss, es_loss)`` strictly from ``train_r`` (positive loss convention)."""
    if method == "gaussian":
        mu = float(np.mean(train_r))
        sig = float(np.std(train_r, ddof=1))
        z = float(stats.norm.ppf(alpha))
        var_v = max(0.0, -(mu + z * sig))
        es_v = max(var_v, -(mu - sig * float(stats.norm.pdf(z)) / alpha))
        return var_v, es_v

    if method == "student_t":
        try:
            df_t, loc_t, scale_t = stats.t.fit(train_r)
            df_t = max(2.2, min(df_t, 200.0))
            t_q = float(stats.t.ppf(alpha, df_t, loc=loc_t, scale=scale_t))
            var_v = max(0.0, -t_q)
            tail = train_r[train_r <= t_q]
            es_v = max(var_v, float(-np.mean(tail))) if len(tail) else var_v
            return var_v, es_v
        except Exception:
            pass

    if method == "ewma":
        lam = 0.94
        var_e = float(np.var(train_r[: min(20, len(train_r))], ddof=1))
        for x in train_r:
            var_e = lam * var_e + (1.0 - lam) * (x**2)
        sig_e = float(np.sqrt(max(var_e, 1e-12)))
        z = float(stats.norm.ppf(alpha))
        var_v = max(0.0, -z * sig_e)
        es_v = max(var_v, sig_e * float(stats.norm.pdf(z)) / alpha)
        return var_v, es_v

    # Default: Historical empirical quantile
    q = float(np.quantile(train_r, alpha))
    var_v = max(0.0, -q)
    tail = train_r[train_r <= q]
    es_v = max(var_v, float(-np.mean(tail))) if len(tail) else var_v
    return var_v, es_v


def backtest_var_es(
    returns: np.ndarray,
    dates: list[str],
    *,
    train_window: int = 252,
    confidence_level: float = 0.95,
    method: VaRMethod = "historical",
    es_bootstrap_resamples: int = 400,
    seed: int = 42,
) -> VaRBacktestResult:
    """Out-of-sample rolling 1-day VaR & ES backtest with zero look-ahead.

    Reports Kupiec unconditional coverage, Christoffersen independence, Conditional
    Coverage, transition matrix counts, and bootstrap-calibrated Acerbi-Szekely Z2 ES test.
    Never conflates failure to reject a null hypothesis with proof that a model is correct.
    """
    r = np.asarray(returns, dtype=float)
    n_total = len(r)
    alpha = 1.0 - confidence_level
    tw = max(40, min(train_window, n_total // 2)) if n_total <= train_window + 20 else train_window

    hits: list[int] = []
    es_terms: list[float] = []
    tail_expected: list[float] = []
    tail_realized: list[float] = []
    recent_exc: list[dict] = []

    for t in range(tw, n_total):
        train_slice = r[max(0, t - tw) : t]  # STRICTLY before t!
        var_t, es_t = _estimate_var_es_1d(train_slice, alpha, method)
        loss_t = -r[t]
        exceeded = 1 if loss_t > var_t else 0
        hits.append(exceeded)
        # Acerbi-Szekely (2014) Z2 statistic component: 1 - (loss_t * I) / (alpha * ES_t)
        if es_t > 1e-10:
            es_terms.append(1.0 - (loss_t * exceeded) / (alpha * es_t))
        if exceeded:
            tail_expected.append(float(es_t))
            tail_realized.append(float(loss_t))
            recent_exc.append(
                {
                    "date": dates[t] if t < len(dates) else str(t),
                    "loss": round(float(loss_t), 6),
                    "var_threshold": round(float(var_t), 6),
                    "es_threshold": round(float(es_t), 6),
                }
            )

    n = len(hits)
    x = int(sum(hits))
    p_hat = x / n if n else 0.0
    expected_exc = n * alpha
    sig_level = 0.05

    # Kupiec (1995) POF unconditional coverage test
    kupiec_lr = None
    kupiec_p = None
    kupiec_pass = None
    if n > 0:
        if x == 0:
            kupiec_lr = float(-2.0 * n * np.log(max(1.0 - alpha, 1e-12)))
        elif x == n:
            kupiec_lr = float(-2.0 * n * np.log(max(alpha, 1e-12)))
        else:
            ll_null = (n - x) * np.log(1.0 - alpha) + x * np.log(alpha)
            ll_alt = (n - x) * np.log(1.0 - p_hat) + x * np.log(p_hat)
            kupiec_lr = float(max(0.0, -2.0 * (ll_null - ll_alt)))
        kupiec_p = float(stats.chi2.sf(kupiec_lr, df=1))
        kupiec_pass = bool(kupiec_p >= sig_level)

    kupiec_interp = (
        f"Reject unconditional coverage null (p={kupiec_p:.4f} < {sig_level}): observed exception rate differs significantly from expected."
        if kupiec_p is not None and kupiec_p < sig_level
        else f"Fail to reject unconditional coverage null (p={kupiec_p:.4f}). Not proof that the VaR model is correctly specified."
    )

    # Christoffersen (1998) independence test (Markov transitions)
    n00 = n01 = n10 = n11 = 0
    for prev_h, cur_h in zip(hits[:-1], hits[1:]):
        if prev_h == 0 and cur_h == 0:
            n00 += 1
        elif prev_h == 0 and cur_h == 1:
            n01 += 1
        elif prev_h == 1 and cur_h == 0:
            n10 += 1
        else:
            n11 += 1
    transitions = {"n00": n00, "n01": n01, "n10": n10, "n11": n11}

    lr_ind = None
    p_ind = None
    cc_lr = None
    cc_p = None
    if (n00 + n01) > 0 and (n10 + n11) > 0 and (n01 + n11) > 0 and (n00 + n10) > 0:
        pi0 = n01 / (n00 + n01)
        pi1 = n11 / (n10 + n11)
        pi = (n01 + n11) / (n00 + n01 + n10 + n11)
        ll_uncond = (n00 + n10) * np.log(max(1 - pi, 1e-12)) + (n01 + n11) * np.log(max(pi, 1e-12))
        ll_markov = (
            (n00 * np.log(max(1 - pi0, 1e-12)) if n00 > 0 else 0.0)
            + (n01 * np.log(max(pi0, 1e-12)) if n01 > 0 else 0.0)
            + (n10 * np.log(max(1 - pi1, 1e-12)) if n10 > 0 else 0.0)
            + (n11 * np.log(max(pi1, 1e-12)) if n11 > 0 else 0.0)
        )
        lr_ind = float(max(0.0, -2.0 * (ll_uncond - ll_markov)))
        p_ind = float(stats.chi2.sf(lr_ind, df=1))
        if kupiec_lr is not None:
            cc_lr = float(kupiec_lr + lr_ind)
            cc_p = float(stats.chi2.sf(cc_lr, df=2))
        ind_interp = (
            f"Reject independence null (p={p_ind:.4f} < {sig_level}): VaR exceptions show clustering."
            if p_ind < sig_level
            else f"Fail to reject independence null (p={p_ind:.4f}). Not proof of absence of clustering."
        )
        cc_interp = (
            f"Reject conditional coverage null (p={cc_p:.4f} < {sig_level})."
            if cc_p is not None and cc_p < sig_level
            else f"Fail to reject conditional coverage null (p={cc_p:.4f})."
        )
    else:
        ind_interp = "Undefined (edge case: zero exceptions, all exceptions, or degenerate Markov transition counts)."
        cc_interp = "Unavailable because Christoffersen independence test is undefined for this exception sequence."

    # Acerbi-Szekely (2014) Z2 ES test + one-sided moving-block bootstrap reference p-value
    es_z2 = float(np.mean(es_terms)) if es_terms else None
    es_p = None
    if es_z2 is not None and len(es_terms) >= 30 and es_bootstrap_resamples > 0:
        rng = np.random.default_rng(seed)
        arr = np.asarray(es_terms, dtype=float)
        # Center under H0: E[Z2] = 0
        centered = arr - float(np.mean(arr))
        m = len(centered)
        blk = 5
        n_blk = int(np.ceil(m / blk))
        max_st = m - blk
        boot_means = np.empty(es_bootstrap_resamples, dtype=float)
        for bi in range(es_bootstrap_resamples):
            starts = rng.integers(0, max_st + 1, size=n_blk)
            sample = np.concatenate([centered[s : s + blk] for s in starts])[:m]
            boot_means[bi] = float(np.mean(sample))
        # One-sided test H1: E[Z2] < 0 (under-estimated ES tail losses)
        es_p = float(np.mean(boot_means <= es_z2))

    if es_p is not None:
        es_interp = (
            f"Reject ES adequacy null (bootstrap p={es_p:.4f} < {sig_level}): realized tail losses exceed expected ES."
            if es_p < sig_level
            else f"Fail to reject ES adequacy null (bootstrap p={es_p:.4f}). Raw Z2 near zero is NOT proof of ES correctness."
        )
    else:
        es_interp = "Bootstrap ES p-value unavailable (insufficient sample or resamples=0)."

    low_power = (
        f"Low statistical power: only {n} out-of-sample sessions (expected {expected_exc:.1f} exceptions)."
        if n < 250 or expected_exc < 5.0
        else None
    )

    return VaRBacktestResult(
        confidence_level=confidence_level,
        method=method,
        observations=n,
        train_window=tw,
        exception_count=x,
        exception_rate=round(p_hat, 4),
        expected_rate=round(alpha, 4),
        expected_exceptions=round(expected_exc, 2),
        significance_level=sig_level,
        transition_counts=transitions,
        kupiec_lr_stat=round(kupiec_lr, 4) if kupiec_lr is not None else None,
        kupiec_pvalue=round(kupiec_p, 4) if kupiec_p is not None else None,
        kupiec_pass=kupiec_pass,
        kupiec_interpretation=kupiec_interp,
        christoffersen_lr_ind=round(lr_ind, 4) if lr_ind is not None else None,
        christoffersen_pvalue=round(p_ind, 4) if p_ind is not None else None,
        christoffersen_interpretation=ind_interp,
        conditional_coverage_lr=round(cc_lr, 4) if cc_lr is not None else None,
        conditional_coverage_pvalue=round(cc_p, 4) if cc_p is not None else None,
        conditional_coverage_interpretation=cc_interp,
        es_z2_stat=round(es_z2, 4) if es_z2 is not None else None,
        es_z2_pvalue=round(es_p, 4) if es_p is not None else None,
        es_tail_observations=len(tail_realized),
        es_expected_tail_loss=round(float(np.mean(tail_expected)), 6) if tail_expected else None,
        es_realized_tail_loss=round(float(np.mean(tail_realized)), 6) if tail_realized else None,
        es_bootstrap_resamples=es_bootstrap_resamples,
        es_bootstrap_seed=seed,
        es_interpretation=es_interp,
        es_note=(
            "Acerbi-Szekely (2014) Z2 statistic calibrated via centered moving-block bootstrap (block=5). "
            "Separate from VaR backtesting; NOT a regulatory compliance certification."
        ),
        low_power_warning=low_power,
        recent_exceptions=recent_exc[-15:],
    )
