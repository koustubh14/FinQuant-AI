"""Historical, hypothetical, and reverse stress-testing engine (deterministic scenario math)."""

import numpy as np
import pandas as pd

from app.risk_intelligence.schemas import HypotheticalShock, PortfolioHolding


def default_hypothetical_scenarios() -> list[HypotheticalShock]:
    return [
        HypotheticalShock(
            name="Broad Equity Sell-off (-20%)",
            broad_equity_shock=-0.20,
        ),
        HypotheticalShock(
            name="Banking & Financial Stress (-25% Financials, -10% Broad)",
            broad_equity_shock=-0.10,
            sector_shocks={"Financial Services": -0.25},
        ),
        HypotheticalShock(
            name="IT Export Shock (-18% IT, +5% FX)",
            sector_shocks={"Information Technology": -0.18},
            fx_shock_pct=0.05,
        ),
        HypotheticalShock(
            name="Rate Spike (+200 bps, -12% Broad)",
            broad_equity_shock=-0.12,
            interest_rate_bps=200.0,
        ),
    ]


def run_stress_tests(
    returns_df: pd.DataFrame,
    holdings: list[PortfolioHolding],
    norm_weights: dict[str, float],
    *,
    scenarios: list[HypotheticalShock] | None = None,
    reverse_target_loss: float = 0.20,
) -> dict:
    """Compute historical stress windows, hypothetical shocks & deterministic reverse stress."""
    tickers = list(returns_df.columns)
    w_vec = np.array([norm_weights[t] for t in tickers], dtype=float)
    sector_map = {h.ticker: h.sector for h in holdings}
    port_r = pd.Series(returns_df.to_numpy(dtype=float) @ w_vec, index=returns_df.index)

    # 1. Historical stress windows (worst non-overlapping 20-day and 60-day observed cumulative returns)
    historical: list[dict] = []
    for win in (20, 60):
        if len(port_r) < win + 5:
            continue
        roll_cum = (1.0 + port_r).rolling(win).apply(np.prod, raw=True) - 1.0
        end_dt = roll_cum.idxmin()
        end_pos = returns_df.index.get_loc(end_dt)
        start_pos = end_pos - win + 1
        start_dt = returns_df.index[start_pos]
        window_slice = returns_df.iloc[start_pos : end_pos + 1]
        win_port = port_r.iloc[start_pos : end_pos + 1]
        worst_session = float(win_port.min())
        cum_loss = max(0.0, -float(roll_cum.loc[end_dt]))
        # Measure recovery sessions back to pre-window wealth level
        pre_wealth = 1.0
        post_rets = port_r.iloc[start_pos:].to_numpy(dtype=float)
        post_wealth = np.cumprod(1.0 + post_rets)
        rec_sessions = None
        if end_pos + 1 < len(port_r):
            after = np.where(post_wealth[win:] >= pre_wealth)[0]
            if len(after) > 0:
                rec_sessions = int(win + after[0])
        asset_impacts = {}
        for t in tickers:
            cum_t = float(np.prod(1.0 + window_slice[t].to_numpy()) - 1.0)
            asset_impacts[t] = {
                "asset_return": round(cum_t, 6),
                "portfolio_contribution": round(cum_t * norm_weights[t], 6),
            }
        historical.append(
            {
                "label": f"Worst Observed {win}-Session Window",
                "window_sessions": win,
                "start_date": start_dt.date().isoformat(),
                "end_date": end_dt.date().isoformat(),
                "portfolio_return": round(float(roll_cum.loc[end_dt]), 6),
                "cumulative_loss": round(cum_loss, 6),
                "worst_session_loss": round(max(0.0, -worst_session), 6),
                "recovery_sessions": rec_sessions,
                "asset_contributions": asset_impacts,
                "source": "actual_observed_yahoo_finance_returns",
                "note": "Backward-looking observed loss window; NOT a forecast.",
            }
        )

    # 2. Hypothetical deterministic shocks (zero probability assigned!)
    hypo_list = scenarios if scenarios else default_hypothetical_scenarios()
    hypothetical: list[dict] = []
    for sc in hypo_list:
        total_loss = 0.0
        contrib: dict[str, float] = {}
        for t in tickers:
            sec = sector_map.get(t, "Unspecified")
            # Priority: ticker shock > sector shock > broad equity shock
            if t in sc.ticker_shocks:
                sh = sc.ticker_shocks[t]
            elif sec in sc.sector_shocks:
                sh = sc.sector_shocks[sec]
            else:
                sh = sc.broad_equity_shock
            impact = norm_weights[t] * sh
            contrib[t] = round(impact, 6)
            total_loss += impact
        hypothetical.append(
            {
                "name": sc.name,
                "portfolio_pnl_pct": round(total_loss, 6),
                "portfolio_loss_pct": round(max(0.0, -total_loss), 6),
                "asset_contributions": contrib,
                "assumptions": sc.model_dump(mode="json"),
                "probability_assigned": None,
                "note": "Deterministic hypothetical scenario — NO probability implied.",
            }
        )

    # 3. Deterministic Reverse Stress Test: uniform equity shock reaching target loss
    eq_exposure = float(np.sum(np.abs(w_vec)))
    uniform_shock = -(reverse_target_loss / eq_exposure) if eq_exposure > 1e-9 else None
    reverse = {
        "target_portfolio_loss": reverse_target_loss,
        "total_equity_exposure": round(eq_exposure, 6),
        "required_uniform_equity_shock": round(uniform_shock, 6)
        if uniform_shock is not None
        else None,
        "feasible": (uniform_shock is not None and abs(uniform_shock) <= 1.0),
        "note": (
            f"A uniform {uniform_shock * 100:.1f}% drop across all risky holdings generates a "
            f"{reverse_target_loss * 100:.1f}% portfolio loss (cash absorbs zero shock)."
            if uniform_shock is not None
            else "Insufficient equity exposure."
        ),
    }

    return {
        "historical_scenarios": historical,
        "hypothetical_scenarios": hypothetical,
        "reverse_stress_test": reverse,
        "disclaimer": "All stress scenarios are deterministic calculations, NOT probabilistic forecasts.",
    }
