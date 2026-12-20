"""Realistic portfolio construction: BUY_AND_HOLD, MONTHLY, QUARTERLY & CONSTANT_WEIGHT."""

import numpy as np
import pandas as pd

from app.risk_intelligence.asset_risk import compute_drawdown_summary
from app.risk_intelligence.schemas import RebalanceMode


def simulate_portfolio_path(
    returns_df: pd.DataFrame,
    initial_weights: dict[str, float],
    *,
    cash_weight: float = 0.0,
    mode: RebalanceMode = "BUY_AND_HOLD",
    annual_cash_return: float = 0.0,
    transaction_cost_bps: float = 0.0,
    slippage_bps: float = 0.0,
    annualization: int = 252,
) -> dict:
    """Simulate gross & net portfolio return path with explicit cash & cost assumptions.

    Never invents trading costs or cash returns — defaults to 0.0 unless user provides them.
    """
    tickers = list(returns_df.columns)
    target_w = np.array([initial_weights.get(t, 0.0) for t in tickers], dtype=float)
    target_cash = float(cash_weight)
    r_mat = returns_df.to_numpy(dtype=float)
    dates = returns_df.index
    n, p = r_mat.shape

    daily_cash_r = (
        (1.0 + annual_cash_return) ** (1.0 / annualization) - 1.0
        if annual_cash_return != 0.0
        else 0.0
    )
    cost_rate = (transaction_cost_bps + slippage_bps) / 10_000.0

    cur_w = target_w.copy()
    cur_c = target_cash
    gross_rets = np.empty(n, dtype=float)
    net_rets = np.empty(n, dtype=float)
    rebalance_events = 0
    total_turnover = 0.0
    total_cost_paid = 0.0

    prev_month = dates[0].month
    prev_quarter = (dates[0].year, (dates[0].month - 1) // 3)

    for t in range(n):
        dt = dates[t]
        # Decide whether to rebalance at start of session t (never at t=0)
        do_rebal = False
        if t > 0:
            if mode == "CONSTANT_WEIGHT":
                do_rebal = True
            elif mode == "MONTHLY_REBALANCE" and dt.month != prev_month:
                do_rebal = True
            elif mode == "QUARTERLY_REBALANCE" and (dt.year, (dt.month - 1) // 3) != prev_quarter:
                do_rebal = True

        turn_t = 0.0
        cost_t = 0.0
        if do_rebal:
            # One-way turnover = 0.5 * sum(|w_target - w_current|) across risky + cash
            diff_sum = float(np.sum(np.abs(target_w - cur_w)) + abs(target_cash - cur_c))
            turn_t = 0.5 * diff_sum
            cost_t = float(np.sum(np.abs(target_w - cur_w))) * cost_rate
            total_turnover += turn_t
            total_cost_paid += cost_t
            cur_w = target_w.copy()
            cur_c = target_cash
            rebalance_events += 1

        prev_month = dt.month
        prev_quarter = (dt.year, (dt.month - 1) // 3)

        # Apply session returns
        r_vec = r_mat[t]
        g_ret = float(np.dot(cur_w, r_vec) + cur_c * daily_cash_r)
        n_ret = g_ret - cost_t
        gross_rets[t] = g_ret
        net_rets[t] = n_ret

        # Drift weights after session returns so CONSTANT_WEIGHT accurately measures daily rebalance turnover
        denom = 1.0 + g_ret
        if denom > 1e-9:
            cur_w = cur_w * (1.0 + r_vec) / denom
            cur_c = cur_c * (1.0 + daily_cash_r) / denom

    g_series = pd.Series(gross_rets, index=dates, name="gross")
    n_series = pd.Series(net_rets, index=dates, name="net")
    g_wealth = float(np.prod(1.0 + gross_rets))
    n_wealth = float(np.prod(1.0 + net_rets))
    years = max(n / float(annualization), 1e-6)
    g_dd = compute_drawdown_summary(g_series)
    n_dd = compute_drawdown_summary(n_series)

    def _var_cvar(arr: np.ndarray, conf: float) -> tuple[float, float]:
        q = float(np.quantile(arr, 1.0 - conf))
        v = max(0.0, -q)
        tail = arr[arr <= q]
        c = max(v, float(-np.mean(tail))) if len(tail) else v
        return round(v, 6), round(c, 6)

    g_v95, g_c95 = _var_cvar(gross_rets, 0.95)
    n_v95, n_c95 = _var_cvar(net_rets, 0.95)

    return {
        "mode": mode,
        "implied_rebalancing_assumption": {
            "BUY_AND_HOLD": "Initial weights only; weights drift freely with asset returns (no turnover).",
            "MONTHLY_REBALANCE": "Rebalanced at first observed NSE trading session of each calendar month.",
            "QUARTERLY_REBALANCE": "Rebalanced at first observed NSE trading session of each calendar quarter.",
            "CONSTANT_WEIGHT": "Theoretical daily rebalancing back to target weights every session.",
        }[mode],
        "observations": int(n),
        "cash_weight": round(target_cash, 6),
        "annual_cash_return_assumption": annual_cash_return,
        "transaction_cost_bps": transaction_cost_bps,
        "slippage_bps": slippage_bps,
        "rebalance_events": int(rebalance_events),
        "total_one_way_turnover": round(total_turnover, 4),
        "annualized_turnover": round(total_turnover / years, 4),
        "total_cost_drag_fraction": round(total_cost_paid, 6),
        "gross": {
            "total_return": round(g_wealth - 1.0, 6),
            "annualized_return": round((g_wealth ** (1.0 / years)) - 1.0, 6)
            if g_wealth > 0
            else -1.0,
            "annualized_volatility": round(
                float(np.std(gross_rets, ddof=1) * np.sqrt(annualization)), 6
            ),
            "max_drawdown": g_dd.max_drawdown,
            "var_95_1d": g_v95,
            "cvar_95_1d": g_c95,
        },
        "net": {
            "total_return": round(n_wealth - 1.0, 6),
            "annualized_return": round((n_wealth ** (1.0 / years)) - 1.0, 6)
            if n_wealth > 0
            else -1.0,
            "annualized_volatility": round(
                float(np.std(net_rets, ddof=1) * np.sqrt(annualization)), 6
            ),
            "max_drawdown": n_dd.max_drawdown,
            "var_95_1d": n_v95,
            "cvar_95_1d": n_c95,
        },
        "ending_drifted_weights": {t: round(float(w), 6) for t, w in zip(tickers, cur_w)},
        "ending_cash_weight": round(float(cur_c), 6),
    }
