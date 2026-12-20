"""Phase 4 reproducible live NSE risk, portfolio attribution, stress & VaR/ES backtest evaluation."""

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
from app.risk_intelligence.asset_risk import analyze_asset_risk  # noqa: E402
from app.risk_intelligence.backtest import backtest_var_es  # noqa: E402
from app.risk_intelligence.portfolio import (  # noqa: E402
    align_portfolio_returns,
    analyze_portfolio_risk,
    normalize_holdings,
)
from app.risk_intelligence.schemas import PortfolioHolding  # noqa: E402
from app.risk_intelligence.stress import run_stress_tests  # noqa: E402

REPORT_PATH = ROOT / "evaluations" / "reports" / "phase4_eval_report.json"


def main() -> None:
    t0 = time.perf_counter()
    provider = YahooProvider()

    # Fetch 5-year NSE histories once (₹0 Yahoo Finance)
    raw = {}
    for t, sym in [
        ("RELIANCE", "RELIANCE.NS"),
        ("HDFCBANK", "HDFCBANK.NS"),
        ("INFY", "INFY.NS"),
        ("TCS", "TCS.NS"),
        ("TMPV", "TMPV.NS"),
        ("TMCV", "TMCV.NS"),
    ]:
        raw[t] = provider.fetch(sym, "5y", optional=False).history

    bench_df = provider.fetch("^NSEI", "5y", optional=False).history

    # 1. Individual asset risk
    asset_summaries = {}
    for t, df in raw.items():
        res = analyze_asset_risk(
            df,
            ticker=t,
            exchange="NSE",
            provider="yahoo_finance",
            return_definition="simple",
            price_basis="adjusted_close",
            annual_risk_free_rate=None,  # never fabricated!
            benchmark_frame=bench_df,
            benchmark_symbol="^NSEI",
            bootstrap_resamples=200,
        )
        v95_1 = next(
            (v for v in res.var_cvar if v.horizon_days == 1 and v.confidence_level == 0.95), None
        )
        asset_summaries[t] = {
            "observations": res.provenance.observations,
            "start_date": res.provenance.start_date,
            "end_date": res.provenance.end_date,
            "annualized_vol": res.volatility.annualized_volatility,
            "ewma_vol_ann": res.volatility.ewma_annualized,
            "max_drawdown": res.downside.max_drawdown,
            "max_dd_duration": res.downside.max_drawdown_duration_sessions,
            "hist_var_95_1d": v95_1.historical_var if v95_1 else None,
            "hist_cvar_95_1d": v95_1.historical_cvar if v95_1 else None,
            "skewness": res.distribution.skewness,
            "excess_kurtosis": res.distribution.excess_kurtosis,
            "beta_vs_nifty": res.risk_adjusted.beta,
            "bootstrap_vol_ci_95": res.uncertainty.annualized_vol_ci if res.uncertainty else None,
            "warnings": res.warnings,
        }
        print(
            f"ASSET {t:<9} | obs={res.provenance.observations:<4} | ann_vol={res.volatility.annualized_volatility:.4f} "
            f"| mdd={res.downside.max_drawdown:.4f} | var95={v95_1.historical_var:.4f} | cvar95={v95_1.historical_cvar:.4f}"
        )

    # 2. Sample 4-stock India research portfolio (equal-weight 22.5% each + 10% cash)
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
    p_frames = {h.ticker: raw[h.ticker] for h in holdings}
    p_res = analyze_portfolio_risk(
        p_frames, holdings, cash_weight=0.10, cov_estimator="ledoit_wolf"
    )
    print(
        f"\nPORTFOLIO (4-stock + 10% cash) | obs={p_res.covariance.complete_case_observations} "
        f"| vol_ann={p_res.portfolio_volatility_annualized:.4f} | ccr_sum={p_res.contributions_sum:.4f} "
        f"| diff={p_res.reconciliation_diff:.2e} | reconciled={p_res.reconciled} "
        f"| shrinkage={p_res.covariance.shrinkage_coefficient}"
    )

    # 3. Stress tests & VaR/ES Backtests
    norm_w, _, _ = normalize_holdings(holdings, cash_weight=0.10)
    ret_df, _, _ = align_portfolio_returns(p_frames)
    stress_out = run_stress_tests(ret_df, holdings, norm_w, reverse_target_loss=0.20)
    w_vec = np.array([norm_w[t] for t in ret_df.columns], dtype=float)
    port_r = ret_df.to_numpy(dtype=float) @ w_vec
    dates = [d.date().isoformat() for d in ret_df.index]

    backtests = {}
    for method in ("historical", "gaussian", "student_t", "ewma"):
        bt = backtest_var_es(port_r, dates, train_window=252, confidence_level=0.95, method=method)  # type: ignore[arg-type]
        backtests[method] = bt.model_dump(mode="json")
        print(
            f"BACKTEST {method:<10} | n={bt.observations} | exc={bt.exception_count}/{bt.expected_exceptions:.1f} "
            f"| rate={bt.exception_rate:.4f} | kupiec_p={bt.kupiec_pvalue} | es_z2={bt.es_z2_stat}"
        )

    elapsed = round(time.perf_counter() - t0, 2)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": "phase-4-risk-intelligence",
        "zero_cost_compliant": True,
        "llm_used": False,
        "elapsed_seconds": elapsed,
        "asset_risk": asset_summaries,
        "portfolio_risk": p_res.model_dump(mode="json"),
        "stress_tests": stress_out,
        "var_es_backtests": backtests,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nPhase 4 report written to {REPORT_PATH} in {elapsed}s")


if __name__ == "__main__":
    main()
