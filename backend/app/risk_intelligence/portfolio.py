"""Multi-asset portfolio risk, Ledoit-Wolf shrinkage covariance, attribution & concentration."""

import uuid
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf

from app.risk_intelligence.asset_risk import (
    CODE_VERSION,
    _ewma_vol,
    compute_drawdown_summary,
    compute_risk_adjusted,
    compute_var_cvar_block,
)
from app.risk_intelligence.returns import (
    build_provenance,
    compute_returns,
    extract_clean_price_series,
)
from app.risk_intelligence.schemas import (
    AssetContribution,
    ConcentrationSummary,
    CovarianceSummary,
    CovEstimator,
    PortfolioHolding,
    PortfolioRiskResponse,
    PriceBasis,
    ReturnDefinition,
    VaRCVaRMetric,
)


def normalize_holdings(
    holdings: list[PortfolioHolding],
    *,
    cash_weight: float = 0.0,
    allow_short_or_leverage: bool = False,
) -> tuple[dict[str, float], float, list[str]]:
    """Validate long-only vs short/leveraged exposures and normalize weights cleanly."""
    warnings: list[str] = []
    agg: dict[str, float] = {}
    for h in holdings:
        if h.weight < 0 and not allow_short_or_leverage:
            raise ValueError(
                f"Short weight detected for {h.ticker} ({h.weight}). Set allow_short_or_leverage=true explicitly."
            )
        agg[h.ticker] = agg.get(h.ticker, 0.0) + h.weight

    gross = sum(abs(w) for w in agg.values())
    total_with_cash = sum(agg.values()) + cash_weight
    if gross <= 0:
        raise ValueError("Portfolio must have positive risky exposure.")
    if not allow_short_or_leverage and total_with_cash > 1.001:
        warnings.append(
            f"Input weights + cash summed to {total_with_cash:.4f}; normalized risky weights to {(1.0 - cash_weight):.4f}."
        )
        scale = (1.0 - cash_weight) / sum(agg.values())
        norm = {k: v * scale for k, v in agg.items()}
    elif not allow_short_or_leverage and abs(total_with_cash - 1.0) > 1e-4:
        warnings.append(
            f"Input weights + cash summed to {total_with_cash:.4f}; normalized risky weights to {(1.0 - cash_weight):.4f}."
        )
        scale = (1.0 - cash_weight) / sum(agg.values())
        norm = {k: v * scale for k, v in agg.items()}
    else:
        norm = dict(agg)
    return norm, cash_weight, warnings


def align_portfolio_returns(
    frames: dict[str, pd.DataFrame],
    *,
    return_definition: ReturnDefinition = "simple",
    price_basis: PriceBasis = "adjusted_close",
) -> tuple[pd.DataFrame, dict[str, dict[str, int]], list[str]]:
    """Align return series strictly on common complete-case dates (NO silent forward-fill)."""
    ret_series: dict[str, pd.Series] = {}
    warnings: list[str] = []
    for sym, df in frames.items():
        prices, w = extract_clean_price_series(df, ticker=sym, price_basis=price_basis)
        warnings.extend(w)
        ret_series[sym] = compute_returns(prices, return_definition)

    combined = pd.concat(ret_series, axis=1)
    tickers = list(combined.columns)
    pairwise: dict[str, dict[str, int]] = {}
    for a in tickers:
        pairwise[a] = {}
        for b in tickers:
            pairwise[a][b] = int(combined[[a, b]].dropna().shape[0])

    complete = combined.dropna()
    dropped = int(len(combined) - len(complete))
    if dropped > 0:
        warnings.append(
            f"Dropped {dropped} non-overlapping date(s) across assets; covariance uses {len(complete)} complete-case sessions."
        )
    if len(complete) < 30:
        raise ValueError(
            f"Insufficient complete-case overlapping sessions across portfolio ({len(complete)} < 30)."
        )
    return complete, pairwise, warnings


def estimate_covariance(
    returns_df: pd.DataFrame,
    pairwise: dict[str, dict[str, int]],
    *,
    estimator: CovEstimator = "ledoit_wolf",
    annualization: int = 252,
) -> tuple[np.ndarray, CovarianceSummary]:
    tickers = list(returns_df.columns)
    x = returns_df.to_numpy(dtype=float)
    n, p = x.shape
    shrinkage: float | None = None
    stability_warnings: list[str] = []

    if p == 1:
        var_d = float(np.var(x[:, 0], ddof=1))
        cov_d = np.array([[var_d]])
        corr = np.array([[1.0]])
    elif estimator == "ledoit_wolf" and n >= 10:
        lw = LedoitWolf(assume_centered=False).fit(x)
        cov_d = lw.covariance_
        shrinkage = round(float(lw.shrinkage_), 4)
        stds = np.sqrt(np.maximum(np.diag(cov_d), 1e-18))
        corr = cov_d / np.outer(stds, stds)
        corr = np.clip(corr, -1.0, 1.0)
        np.fill_diagonal(corr, 1.0)
    else:
        cov_d = np.cov(x, rowvar=False, ddof=1)
        stds = np.sqrt(np.maximum(np.diag(cov_d), 1e-18))
        corr = cov_d / np.outer(stds, stds)
        corr = np.clip(corr, -1.0, 1.0)
        np.fill_diagonal(corr, 1.0)

    if n < 120:
        stability_warnings.append(
            f"Short complete-case window ({n} sessions) may yield unstable correlation estimates."
        )
    if p >= 2:
        high_corr = []
        for i in range(p):
            for j in range(i + 1, p):
                if abs(corr[i, j]) >= 0.85:
                    high_corr.append(f"{tickers[i]}/{tickers[j]}={corr[i, j]:.2f}")
        if high_corr:
            stability_warnings.append("High pairwise correlation detected: " + ", ".join(high_corr))

    cov_ann = cov_d * float(annualization)
    return cov_ann, CovarianceSummary(
        estimator=estimator,
        shrinkage_coefficient=shrinkage,
        complete_case_observations=n,
        window_start=returns_df.index[0].date().isoformat(),
        window_end=returns_df.index[-1].date().isoformat(),
        pairwise_observations=pairwise,
        tickers=tickers,
        covariance_matrix_annualized=[[round(float(v), 8) for v in row] for row in cov_ann],
        correlation_matrix=[[round(float(v), 4) for v in row] for row in corr],
        stability_warnings=stability_warnings,
    )


def compute_contributions(
    tickers: list[str],
    weights: np.ndarray,
    cov_ann: np.ndarray,
    sectors: dict[str, str],
) -> tuple[float, float, list[AssetContribution], float, float, bool]:
    """Exact Euler volatility decomposition: sum(CCR_i) == sqrt(w' Sigma w)."""
    w = np.asarray(weights, dtype=float)
    var_p = float(max(0.0, w @ cov_ann @ w))
    vol_p = float(np.sqrt(var_p))
    if vol_p <= 1e-12:
        contribs = [
            AssetContribution(
                ticker=t,
                weight=round(float(wi), 6),
                sector=sectors.get(t, "Unspecified"),
                marginal_contribution=0.0,
                component_contribution=0.0,
                pct_contribution=0.0,
            )
            for t, wi in zip(tickers, w)
        ]
        return var_p, vol_p, contribs, 0.0, 0.0, True

    sigma_w = cov_ann @ w
    mcr = sigma_w / vol_p
    ccr = w * mcr
    ccr_sum = float(np.sum(ccr))
    diff = abs(ccr_sum - vol_p)
    reconciled = diff <= 1e-7

    contribs = [
        AssetContribution(
            ticker=t,
            weight=round(float(wi), 6),
            sector=sectors.get(t, "Unspecified"),
            marginal_contribution=round(float(mi), 6),
            component_contribution=round(float(ci), 6),
            pct_contribution=round(float(ci / vol_p * 100.0), 4),
        )
        for t, wi, mi, ci in zip(tickers, w, mcr, ccr)
    ]
    return var_p, vol_p, contribs, ccr_sum, diff, reconciled


def compute_concentration(
    norm_weights: dict[str, float],
    cash_weight: float,
    holdings: list[PortfolioHolding],
    cov_summary: CovarianceSummary,
) -> ConcentrationSummary:
    abs_w = sorted((abs(v) for v in norm_weights.values()), reverse=True)
    top1 = abs_w[0] if abs_w else 0.0
    top5 = sum(abs_w[:5])
    # HHI computed on normalized risky weights (sum = 1 among equities)
    eq_sum = sum(abs(v) for v in norm_weights.values()) or 1.0
    hhi = sum((abs(v) / eq_sum) ** 2 for v in norm_weights.values())
    eff_n = (1.0 / hhi) if hhi > 1e-12 else 0.0

    sector_exp: dict[str, float] = {}
    ind_exp: dict[str, float] = {}
    cls_exp: dict[str, float] = {}
    meta = {h.ticker: h for h in holdings}
    for t, w in norm_weights.items():
        h = meta.get(t)
        sec = h.sector if h else "Unspecified"
        ind = h.industry if h else "Unspecified"
        ac = h.asset_class if h else "Equity"
        sector_exp[sec] = round(sector_exp.get(sec, 0.0) + w, 6)
        ind_exp[ind] = round(ind_exp.get(ind, 0.0) + w, 6)
        cls_exp[ac] = round(cls_exp.get(ac, 0.0) + w, 6)
    if cash_weight > 0:
        cls_exp["Cash"] = round(cash_weight, 6)

    corr_warns = [w for w in cov_summary.stability_warnings if "correlation" in w.lower()]
    return ConcentrationSummary(
        top_1_exposure=round(top1, 6),
        top_5_exposure=round(top5, 6),
        hhi_equity=round(hhi, 6),
        effective_num_positions=round(eff_n, 4),
        sector_exposure=sector_exp,
        industry_exposure=ind_exp,
        asset_class_exposure=cls_exp,
        cash_weight=round(cash_weight, 6),
        correlation_warnings=corr_warns,
    )


def analyze_portfolio_risk(
    frames: dict[str, pd.DataFrame],
    holdings: list[PortfolioHolding],
    *,
    cash_weight: float = 0.0,
    return_definition: ReturnDefinition = "simple",
    price_basis: PriceBasis = "adjusted_close",
    cov_estimator: CovEstimator = "ledoit_wolf",
    annual_risk_free_rate: float | None = None,
    allow_short_or_leverage: bool = False,
) -> PortfolioRiskResponse:
    norm_w, cash_w, warnings = normalize_holdings(
        holdings, cash_weight=cash_weight, allow_short_or_leverage=allow_short_or_leverage
    )
    ret_df, pairwise, align_warns = align_portfolio_returns(
        frames, return_definition=return_definition, price_basis=price_basis
    )
    warnings.extend(align_warns)
    tickers = list(ret_df.columns)
    w_vec = np.array([norm_w[t] for t in tickers], dtype=float)
    sectors = {h.ticker: h.sector for h in holdings}

    cov_ann, cov_sum = estimate_covariance(ret_df, pairwise, estimator=cov_estimator)
    var_p, vol_p, contribs, ccr_sum, rec_diff, reconciled = compute_contributions(
        tickers, w_vec, cov_ann, sectors
    )

    port_rets = pd.Series(
        ret_df.to_numpy(dtype=float) @ w_vec, index=ret_df.index, name="portfolio"
    )
    p_arr = port_rets.to_numpy(dtype=float)
    wealth = np.cumprod(1.0 + p_arr)
    tot_ret = float(wealth[-1] - 1.0)
    ann_ret = float(wealth[-1] ** (252.0 / max(len(p_arr), 1)) - 1.0) if wealth[-1] > 0 else -1.0
    downside = compute_drawdown_summary(port_rets)
    ewma_d = _ewma_vol(p_arr, 0.94)

    var_blocks: list[VaRCVaRMetric] = []
    # Build synthetic wealth index for exact multi-horizon aggregated returns
    w_series = pd.Series(np.insert(wealth, 0, 1.0))
    for h in (1, 5, 20):
        hr = w_series.pct_change(periods=h, fill_method=None).dropna().to_numpy(dtype=float)
        if len(hr) < 20:
            continue
        for conf in (0.95, 0.99):
            var_blocks.append(
                compute_var_cvar_block(
                    hr, horizon=h, confidence=conf, daily_returns=p_arr, ewma_daily=ewma_d
                )
            )

    conc = compute_concentration(norm_w, cash_w, holdings, cov_sum)
    prov = build_provenance(
        symbols=tickers,
        exchange="NSE",
        provider="yahoo_finance",
        index=ret_df.index,
        values=ret_df.to_numpy(),
        return_definition=return_definition,
        price_basis=price_basis,
        ca_warnings=warnings,
    )

    return PortfolioRiskResponse(
        analysis_id=f"PRSK-{uuid.uuid4().hex[:12]}",
        code_version=CODE_VERSION,
        provenance=prov,
        normalized_weights={t: round(float(norm_w[t]), 6) for t in tickers},
        cash_weight=round(cash_w, 6),
        total_return=round(tot_ret, 6),
        annualized_return=round(ann_ret, 6),
        portfolio_volatility_annualized=round(vol_p, 6),
        portfolio_variance_annualized=round(var_p, 8),
        downside=downside,
        var_cvar=var_blocks,
        covariance=cov_sum,
        contributions=contribs,
        contributions_sum=round(ccr_sum, 6),
        reconciliation_diff=round(rec_diff, 10),
        reconciled=reconciled,
        concentration=conc,
        risk_adjusted=compute_risk_adjusted(port_rets, downside, annual_rf=annual_risk_free_rate),
        warnings=warnings + cov_sum.stability_warnings,
        assumptions=[
            "Constant rebalanced portfolio weights assumed over the historical estimation window.",
            "Historical volatility, VaR, and CVaR do NOT guarantee future maximum loss bounds.",
            f"Covariance estimator: {cov_estimator} (complete-case n={cov_sum.complete_case_observations}).",
        ],
        generated_at=datetime.now(timezone.utc).isoformat(),
    )
