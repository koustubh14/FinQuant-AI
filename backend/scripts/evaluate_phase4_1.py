"""Phase 4.1 validation: full Kupiec/Christoffersen/CC + calibrated ES Z2 + rebalancing + block-length sensitivity."""

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.data.market_data import YahooProvider  # noqa: E402
from app.risk_intelligence.asset_risk import moving_block_bootstrap  # noqa: E402
from app.risk_intelligence.backtest import backtest_var_es  # noqa: E402
from app.risk_intelligence.portfolio import (  # noqa: E402
    align_portfolio_returns,
    normalize_holdings,
)
from app.risk_intelligence.rebalancing import simulate_portfolio_path  # noqa: E402
from app.risk_intelligence.schemas import PortfolioHolding  # noqa: E402
from app.risk_intelligence.stress import run_stress_tests  # noqa: E402

REPORT_PATH = ROOT / "evaluations" / "reports" / "phase4_1_eval_report.json"


def main() -> None:
    t0 = time.perf_counter()
    provider = YahooProvider()
    holdings = [
        PortfolioHolding(
            ticker="RELIANCE", weight=0.225, sector="Energy & Conglomerate", industry="Diversified"
        ),
        PortfolioHolding(
            ticker="HDFCBANK", weight=0.225, sector="Financial Services", industry="Banking"
        ),
        PortfolioHolding(
            ticker="INFY", weight=0.225, sector="Information Technology", industry="IT Services"
        ),
        PortfolioHolding(
            ticker="TCS", weight=0.225, sector="Information Technology", industry="IT Services"
        ),
    ]
    frames = {
        h.ticker: provider.fetch(f"{h.ticker}.NS", "5y", optional=False).history for h in holdings
    }
    norm_w, cash_w, _ = normalize_holdings(holdings, cash_weight=0.10)
    ret_df, _, _ = align_portfolio_returns(frames)
    w_vec = np.array([norm_w[t] for t in ret_df.columns], dtype=float)
    port_r = ret_df.to_numpy(dtype=float) @ w_vec
    dates = [d.date().isoformat() for d in ret_df.index]

    # 1. Rebalancing comparison (gross vs net at explicit 10 bps cost, 0% vs 6% cash)
    rebal_0cash = [
        simulate_portfolio_path(
            ret_df,
            norm_w,
            cash_weight=cash_w,
            mode=m,  # type: ignore[arg-type]
            annual_cash_return=0.0,
            transaction_cost_bps=10.0,
        )
        for m in ("BUY_AND_HOLD", "MONTHLY_REBALANCE", "QUARTERLY_REBALANCE", "CONSTANT_WEIGHT")
    ]
    rebal_6cash = simulate_portfolio_path(
        ret_df,
        norm_w,
        cash_weight=cash_w,
        mode="QUARTERLY_REBALANCE",
        annual_cash_return=0.06,
        transaction_cost_bps=10.0,
    )
    for rb in rebal_0cash:
        print(
            f"REBAL {rb['mode']:<20} | events={rb['rebalance_events']:<4} | turn={rb['annualized_turnover']:.3f} "
            f"| gross={rb['gross']['total_return']:.4f} | net={rb['net']['total_return']:.4f} | net_vol={rb['net']['annualized_volatility']:.4f}"
        )

    # 2. Full VaR & ES Backtests (Kupiec, Christoffersen ind, CC, bootstrap ES Z2)
    backtests = {}
    for method in ("historical", "gaussian", "student_t", "ewma"):
        bt = backtest_var_es(
            port_r,
            dates,
            train_window=252,
            confidence_level=0.95,
            method=method,  # type: ignore[arg-type]
            es_bootstrap_resamples=400,
            seed=42,
        )
        backtests[method] = bt.model_dump(mode="json")
        print(
            f"BT {method:<10} | exc={bt.exception_count}/{bt.expected_exceptions:.1f} "
            f"| K_p={bt.kupiec_pvalue} | Ind_p={bt.christoffersen_pvalue} | CC_p={bt.conditional_coverage_pvalue} "
            f"| ES_Z2={bt.es_z2_stat} (boot_p={bt.es_z2_pvalue})"
        )

    # 3. Block-bootstrap sensitivity (block lengths 5, 10, 20)
    bs_sens = {}
    for bl in (5, 10, 20):
        bs = moving_block_bootstrap(port_r, resamples=300, block_length=bl, seed=42)
        if bs:
            bs_sens[f"block_{bl}"] = bs.model_dump(mode="json")
            print(
                f"BOOT block={bl:<2} | vol_CI={bs.annualized_vol_ci} | var95_CI={bs.var_95_ci} | cvar95_CI={bs.cvar_95_ci}"
            )

    # 4. Expanded stress tests with worst-session loss & recovery duration
    stress_out = run_stress_tests(ret_df, holdings, norm_w, reverse_target_loss=0.20)
    for hs in stress_out["historical_scenarios"]:
        print(
            f"STRESS {hs['label']} | {hs['start_date']}..{hs['end_date']} | cum={hs['portfolio_return']:.4f} "
            f"| worst_day={hs['worst_session_loss']:.4f} | recovery_sessions={hs['recovery_sessions']}"
        )

    elapsed = round(time.perf_counter() - t0, 2)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": "phase-4.1-risk-validation",
        "zero_cost_compliant": True,
        "llm_used": False,
        "elapsed_seconds": elapsed,
        "rebalancing_0pct_cash_10bps": rebal_0cash,
        "quarterly_6pct_cash_10bps": rebal_6cash,
        "var_es_backtests": backtests,
        "bootstrap_sensitivity": bs_sens,
        "stress_tests": stress_out,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nPhase 4.1 report written to {REPORT_PATH} in {elapsed}s")


if __name__ == "__main__":
    main()
