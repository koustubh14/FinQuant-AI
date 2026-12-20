"""Individual asset statistical risk metrics, VaR/CVaR, drawdowns & block bootstrap."""

import uuid
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy import stats

from app.risk_intelligence.returns import (
    build_provenance,
    compute_multi_horizon_returns,
    compute_returns,
    extract_clean_price_series,
)
from app.risk_intelligence.schemas import (
    AssetRiskResponse,
    BootstrapUncertainty,
    DistributionSummary,
    DownsideSummary,
    PriceBasis,
    ReturnDefinition,
    RiskAdjustedSummary,
    VaRCVaRMetric,
    VolatilitySummary,
)

CODE_VERSION = "phase4-1.0.0"


def _ewma_vol(returns: np.ndarray, lam: float = 0.94) -> float:
    r = np.asarray(returns, dtype=float)
    var = float(np.var(r[: min(20, len(r))], ddof=1)) if len(r) > 2 else float(np.var(r))
    var = max(var, 1e-12)
    for x in r:
        var = lam * var + (1.0 - lam) * (x**2)
    return float(np.sqrt(max(var, 1e-12)))


def compute_drawdown_summary(returns: pd.Series) -> DownsideSummary:
    """Exact wealth-index drawdown, duration & recovery from a return series."""
    r = returns.to_numpy(dtype=float)
    wealth = np.cumprod(1.0 + r)
    wealth = np.insert(wealth, 0, 1.0)
    peaks = np.maximum.accumulate(wealth)
    dd = (wealth / peaks) - 1.0  # <= 0 always

    # Downside deviation (MAR=0) and semi-deviation (below mean)
    neg = r[r < 0.0]
    down_dev = float(np.sqrt(np.mean(np.minimum(r, 0.0) ** 2)))
    mu = float(np.mean(r))
    semi_dev = float(np.sqrt(np.mean(np.minimum(r - mu, 0.0) ** 2)))
    down_freq = float(len(neg) / len(r)) if len(r) else 0.0

    # Durations & recovery
    max_dur = 0
    cur_dur = 0
    max_rec = 0
    in_dd = False
    for val in dd[1:]:
        if val < -1e-12:
            cur_dur += 1
            in_dd = True
            max_dur = max(max_dur, cur_dur)
        else:
            if in_dd:
                max_rec = max(max_rec, cur_dur)
                in_dd = False
            cur_dur = 0

    return DownsideSummary(
        downside_deviation_daily=round(down_dev, 6),
        downside_deviation_annualized=round(down_dev * np.sqrt(252), 6),
        semi_deviation_daily=round(semi_dev, 6),
        downside_frequency=round(down_freq, 4),
        max_drawdown=round(float(np.min(dd)), 6),
        current_drawdown=round(float(dd[-1]), 6),
        average_drawdown=round(float(np.mean(dd[dd < 0])) if (dd < 0).any() else 0.0, 6),
        max_drawdown_duration_sessions=int(max_dur),
        max_recovery_duration_sessions=int(max_rec) if max_rec > 0 else None,
        currently_underwater=bool(dd[-1] < -1e-6),
    )


def compute_var_cvar_block(
    h_returns: np.ndarray,
    *,
    horizon: int,
    confidence: float,
    daily_returns: np.ndarray,
    ewma_daily: float | None = None,
) -> VaRCVaRMetric:
    """Compute Historical, Gaussian, Student-t, EWMA VaR & TRUE Historical CVaR (positive loss)."""
    r = np.asarray(h_returns, dtype=float)
    r = r[np.isfinite(r)]
    alpha = 1.0 - confidence
    # Sign convention: positive number = loss magnitude (e.g., 0.03 = 3% loss)
    q = float(np.quantile(r, alpha))
    hist_var = max(0.0, -q)
    tail = r[r <= q]
    hist_cvar = max(hist_var, float(-np.mean(tail))) if len(tail) > 0 else hist_var

    mu = float(np.mean(r))
    sigma = float(np.std(r, ddof=1)) if len(r) > 1 else 0.0
    z_alpha = float(stats.norm.ppf(alpha))
    gauss_var = max(0.0, -(mu + z_alpha * sigma))

    # Student-t parametric VaR (MLE fitted strictly on permitted sample)
    t_var = None
    if len(r) >= 30 and sigma > 1e-10:
        try:
            df_t, loc_t, scale_t = stats.t.fit(r)
            df_t = max(2.1, min(df_t, 200.0))
            t_q = float(stats.t.ppf(alpha, df_t, loc=loc_t, scale=scale_t))
            t_var = round(max(0.0, -t_q), 6)
        except Exception:
            t_var = None

    # EWMA volatility VaR (scaled from latest daily EWMA variance)
    ewma_var = None
    if ewma_daily is not None:
        ewma_var = round(max(0.0, -z_alpha * ewma_daily * np.sqrt(horizon)), 6)

    # Separate sqrt(t) approximation from 1-day historical VaR for transparent comparison
    sqrt_t_approx = None
    if horizon > 1 and len(daily_returns) >= 20:
        q1 = float(np.quantile(daily_returns, alpha))
        sqrt_t_approx = round(max(0.0, -q1) * float(np.sqrt(horizon)), 6)

    return VaRCVaRMetric(
        horizon_days=horizon,
        confidence_level=confidence,
        observations=int(len(r)),
        overlapping=(horizon > 1),
        historical_var=round(hist_var, 6),
        gaussian_var=round(gauss_var, 6),
        student_t_var=t_var,
        ewma_var=ewma_var,
        historical_cvar=round(hist_cvar, 6),
        sqrt_t_approx_var=sqrt_t_approx,
        method_note=(
            f"Positive loss convention. Aggregated {horizon}-session returns"
            + (" (overlapping sample)." if horizon > 1 else ".")
            + " CVaR is the conditional mean loss beyond the VaR cutoff."
        ),
    )


def compute_distribution(returns: np.ndarray) -> DistributionSummary:
    r = np.asarray(returns, dtype=float)
    n = len(r)
    std = float(np.std(r, ddof=1)) if n > 1 else 0.0
    skew = float(stats.skew(r, bias=False)) if n >= 3 and std > 1e-12 else None
    kurt = float(stats.kurtosis(r, fisher=True, bias=False)) if n >= 4 and std > 1e-12 else None
    ext = int(np.sum(r <= -0.03))
    pos = int(np.sum(r > 0))
    neg = int(np.sum(r < 0))
    return DistributionSummary(
        n=n,
        mean_daily=round(float(np.mean(r)), 6),
        skewness=round(skew, 4) if skew is not None else None,
        excess_kurtosis=round(kurt, 4) if kurt is not None else None,
        extreme_loss_count_3pct=ext,
        extreme_loss_freq_3pct=round(ext / n, 4) if n else 0.0,
        positive_days=pos,
        negative_days=neg,
        pos_neg_asymmetry_ratio=round(pos / neg, 4) if neg > 0 else None,
    )


def compute_risk_adjusted(
    returns: pd.Series,
    downside: DownsideSummary,
    *,
    annualization: int = 252,
    annual_rf: float | None = None,
    benchmark_returns: pd.Series | None = None,
    benchmark_symbol: str | None = None,
) -> RiskAdjustedSummary:
    r = returns.to_numpy(dtype=float)
    ann_vol = float(np.std(r, ddof=1) * np.sqrt(annualization)) if len(r) > 1 else 0.0
    tot = float(np.prod(1.0 + r) - 1.0)
    ann_ret = (
        float((1.0 + tot) ** (annualization / max(len(r), 1)) - 1.0) if (1.0 + tot) > 0 else -1.0
    )

    sharpe = None
    sortino = None
    notes: list[str] = []
    if annual_rf is None:
        notes.append("Sharpe/Sortino unavailable: no risk-free rate supplied (never fabricated).")
    else:
        excess = ann_ret - annual_rf
        if ann_vol > 1e-10:
            sharpe = round(excess / ann_vol, 4)
        if downside.downside_deviation_annualized > 1e-10:
            sortino = round(excess / downside.downside_deviation_annualized, 4)

    mdd_abs = abs(downside.max_drawdown)
    calmar = round(ann_ret / mdd_abs, 4) if mdd_abs > 1e-8 else None
    mdd_adj = round(tot / mdd_abs, 4) if mdd_abs > 1e-8 else None

    beta = alpha_ann = te = ir = up_cap = down_cap = None
    if benchmark_returns is not None and benchmark_symbol:
        aligned = pd.concat([returns.rename("a"), benchmark_returns.rename("b")], axis=1).dropna()
        if len(aligned) >= 30:
            ra = aligned["a"].to_numpy()
            rb = aligned["b"].to_numpy()
            vb = float(np.var(rb, ddof=1))
            if vb > 1e-12:
                beta = round(float(np.cov(ra, rb, ddof=1)[0, 1] / vb), 4)
                rf_d = (annual_rf or 0.0) / annualization
                alpha_ann = round(
                    float((np.mean(ra - rf_d) - beta * np.mean(rb - rf_d)) * annualization), 4
                )
            diff = ra - rb
            te_val = float(np.std(diff, ddof=1) * np.sqrt(annualization))
            te = round(te_val, 4)
            if te_val > 1e-10:
                ir = round(float((np.mean(diff) * annualization) / te_val), 4)
            up = rb > 0
            dn = rb < 0
            if up.any() and np.mean(rb[up]) > 1e-10:
                up_cap = round(float(np.mean(ra[up]) / np.mean(rb[up])), 4)
            if dn.any() and np.mean(rb[dn]) < -1e-10:
                down_cap = round(float(np.mean(ra[dn]) / np.mean(rb[dn])), 4)
            notes.append(
                f"Benchmark metrics aligned on {len(aligned)} common sessions vs {benchmark_symbol}."
            )
        else:
            notes.append(
                f"Insufficient aligned sessions ({len(aligned)}) for benchmark {benchmark_symbol}."
            )
    else:
        notes.append("Benchmark-relative metrics unavailable: no benchmark series supplied.")

    return RiskAdjustedSummary(
        annual_risk_free_rate=annual_rf,
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        calmar_ratio=calmar,
        mdd_adjusted_return=mdd_adj,
        benchmark_symbol=benchmark_symbol,
        beta=beta,
        alpha_annualized=alpha_ann,
        tracking_error_annualized=te,
        information_ratio=ir,
        upside_capture=up_cap,
        downside_capture=down_cap,
        note=" ".join(notes),
    )


def moving_block_bootstrap(
    returns: np.ndarray,
    *,
    resamples: int = 250,
    block_length: int = 10,
    seed: int = 42,
) -> BootstrapUncertainty | None:
    """Time-series-aware moving-block bootstrap preserving short-range dependence."""
    r = np.asarray(returns, dtype=float)
    n = len(r)
    if resamples <= 0 or n < max(40, block_length * 3):
        return None
    rng = np.random.default_rng(seed)
    vols, var95s, cvar95s, mdds = [], [], [], []
    n_blocks = int(np.ceil(n / block_length))
    max_start = n - block_length

    for _ in range(resamples):
        starts = rng.integers(0, max_start + 1, size=n_blocks)
        sample = np.concatenate([r[s : s + block_length] for s in starts])[:n]
        vols.append(float(np.std(sample, ddof=1) * np.sqrt(252)))
        q = float(np.quantile(sample, 0.05))
        var95s.append(max(0.0, -q))
        tail = sample[sample <= q]
        cvar95s.append(max(0.0, float(-np.mean(tail))) if len(tail) else max(0.0, -q))
        w = np.cumprod(1.0 + sample)
        pk = np.maximum.accumulate(w)
        mdds.append(float(np.min(w / pk - 1.0)))

    def _ci(arr: list[float]) -> list[float]:
        lo, hi = np.quantile(arr, [0.025, 0.975])
        return [round(float(lo), 6), round(float(hi), 6)]

    return BootstrapUncertainty(
        block_length=block_length,
        resamples=resamples,
        sample_size=n,
        seed=seed,
        annualized_vol_ci=_ci(vols),
        var_95_ci=_ci(var95s),
        cvar_95_ci=_ci(cvar95s),
        max_drawdown_ci=_ci(mdds),
        limitations="Moving-block bootstrap assumes approximate weak stationarity; cannot capture unseen regime shifts.",
    )


def analyze_asset_risk(
    frame: pd.DataFrame,
    *,
    ticker: str,
    exchange: str = "NSE",
    provider: str = "yahoo_finance",
    return_definition: ReturnDefinition = "simple",
    price_basis: PriceBasis = "adjusted_close",
    annualization_factor: int = 252,
    annual_risk_free_rate: float | None = None,
    benchmark_frame: pd.DataFrame | None = None,
    benchmark_symbol: str | None = None,
    bootstrap_resamples: int = 250,
) -> AssetRiskResponse:
    prices, warnings = extract_clean_price_series(frame, ticker=ticker, price_basis=price_basis)
    rets = compute_returns(prices, return_definition)
    r_arr = rets.to_numpy(dtype=float)

    daily_vol = float(np.std(r_arr, ddof=1))
    ewma_d = _ewma_vol(r_arr, 0.94)
    vol_sum = VolatilitySummary(
        annualization_factor=annualization_factor,
        daily_volatility=round(daily_vol, 6),
        annualized_volatility=round(daily_vol * np.sqrt(annualization_factor), 6),
        rolling_20_latest=round(
            float(rets.rolling(20).std(ddof=1).iloc[-1] * np.sqrt(annualization_factor)), 6
        )
        if len(rets) >= 20
        else None,
        rolling_60_latest=round(
            float(rets.rolling(60).std(ddof=1).iloc[-1] * np.sqrt(annualization_factor)), 6
        )
        if len(rets) >= 60
        else None,
        rolling_252_latest=round(
            float(rets.rolling(252).std(ddof=1).iloc[-1] * np.sqrt(annualization_factor)), 6
        )
        if len(rets) >= 252
        else None,
        ewma_daily=round(ewma_d, 6),
        ewma_annualized=round(ewma_d * np.sqrt(annualization_factor), 6),
    )

    downside = compute_drawdown_summary(rets)
    var_blocks: list[VaRCVaRMetric] = []
    for h in (1, 5, 20):
        hr = compute_multi_horizon_returns(prices, h, return_definition).to_numpy(dtype=float)
        if len(hr) < 20:
            continue
        for conf in (0.95, 0.99):
            var_blocks.append(
                compute_var_cvar_block(
                    hr, horizon=h, confidence=conf, daily_returns=r_arr, ewma_daily=ewma_d
                )
            )

    bench_rets = None
    if benchmark_frame is not None and benchmark_symbol:
        try:
            bp, b_warns = extract_clean_price_series(
                benchmark_frame, ticker=benchmark_symbol, price_basis=price_basis
            )
            bench_rets = compute_returns(bp, return_definition)
            warnings.extend(b_warns)
        except Exception as exc:
            warnings.append(f"Benchmark {benchmark_symbol} unavailable: {exc}")

    tot = float(prices.iloc[-1] / prices.iloc[0] - 1.0)
    ann_ret = float(
        (prices.iloc[-1] / prices.iloc[0]) ** (annualization_factor / max(len(rets), 1)) - 1.0
    )
    prov = build_provenance(
        symbols=[ticker],
        exchange=exchange,
        provider=provider,
        index=prices.index,
        values=prices.to_numpy(),
        return_definition=return_definition,
        price_basis=price_basis,
        ca_warnings=warnings,
    )

    return AssetRiskResponse(
        analysis_id=f"RSK-{uuid.uuid4().hex[:12]}",
        code_version=CODE_VERSION,
        ticker=ticker,
        provenance=prov,
        total_return=round(tot, 6),
        annualized_return=round(ann_ret, 6),
        volatility=vol_sum,
        downside=downside,
        var_cvar=var_blocks,
        distribution=compute_distribution(r_arr),
        risk_adjusted=compute_risk_adjusted(
            rets,
            downside,
            annualization=annualization_factor,
            annual_rf=annual_risk_free_rate,
            benchmark_returns=bench_rets,
            benchmark_symbol=benchmark_symbol,
        ),
        uncertainty=moving_block_bootstrap(r_arr, resamples=bootstrap_resamples),
        warnings=warnings,
        assumptions=[
            "Historical risk estimates do NOT guarantee maximum future losses.",
            f"Return definition: {return_definition}; price basis: {price_basis}; annualization: {annualization_factor}.",
            "VaR/CVaR reported as positive loss fractions; CVaR always >= VaR for identical tail.",
        ],
        generated_at=datetime.now(timezone.utc).isoformat(),
    )
