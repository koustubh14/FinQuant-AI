"""Phase 3 reproducible evaluation: 7 synthetic correctness series + live NSE pilot universe."""

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.data.market_data import YahooProvider  # noqa: E402
from app.forecast_integrity.data_quality import make_synthetic_series  # noqa: E402
from app.forecast_integrity.engine import run_walk_forward_validation  # noqa: E402
from app.forecast_integrity.store import DEFAULT_FORECAST_DB, ForecastAuditStore  # noqa: E402

REPORT_PATH = ROOT / "evaluations" / "reports" / "phase3_eval_report.json"


def main() -> None:
    t0 = time.perf_counter()
    # 1. Synthetic test series (implementation correctness ONLY — NOT real-market claims!)
    synthetic_results = {}
    for kind in [
        "random_walk",
        "trend",
        "seasonality",
        "structural_break",
        "heteroskedasticity",
        "missing_obs",
        "outliers",
    ]:
        df = make_synthetic_series(kind, n=300, seed=42)
        res = run_walk_forward_validation(
            df,
            ticker=f"SYNTH_{kind.upper()}",
            exchange="SYNTHETIC",
            provider="synthetic_generator",
            target="adjusted_price",
            horizon=5,
            validation_mode="expanding",
            seasonal_period=20 if kind == "seasonality" else None,
            models=["naive_random_walk", "drift", "ar_bic", "ets_holt"]
            + (["seasonal_naive"] if kind == "seasonality" else []),
            max_origins=24,
        )
        synthetic_results[kind] = {
            "trust_status": res.overall_trust_status,
            "data_valid": res.data_quality.valid,
            "flags": res.data_quality.quality_flags,
            "errors": res.data_quality.errors,
            "origins": res.origins_evaluated,
            "headline": res.headline_conclusion,
            "diagnostics_naive": (
                res.model_results[0].diagnostics.model_dump(mode="json")
                if res.model_results and res.model_results[0].diagnostics
                else None
            ),
        }
        print(
            f"SYNTH {kind:<18} | valid={res.data_quality.valid} | status={res.overall_trust_status} | origins={res.origins_evaluated}"
        )

    # 2. Live public NSE universe (Yahoo Finance, ₹0)
    provider = YahooProvider()
    store = ForecastAuditStore(DEFAULT_FORECAST_DB)
    real_results = []
    universe = [
        ("RELIANCE", "RELIANCE.NS", "NSE", "2y"),
        ("HDFCBANK", "HDFCBANK.NS", "NSE", "2y"),
        ("INFY", "INFY.NS", "NSE", "2y"),
        ("TCS", "TCS.NS", "NSE", "2y"),
        ("TMPV", "TMPV.NS", "NSE", "2y"),
        ("TMCV", "TMCV.NS", "NSE", "2y"),
    ]
    for ticker, sym, exch, period in universe:
        try:
            bundle = provider.fetch(sym, period, optional=False)
        except Exception as exc:
            real_results.append(
                {
                    "ticker": ticker,
                    "symbol": sym,
                    "status": "DATA_UNAVAILABLE",
                    "reason": str(exc),
                }
            )
            print(f"REAL  {ticker:<10} | DATA_UNAVAILABLE | {exc}")
            continue

        for target, horizons in [
            ("adjusted_price", [1, 5, 20]),
            ("log_return", [5]),
            ("volatility", [5]),
        ]:
            for h in horizons:
                res = run_walk_forward_validation(
                    bundle.history,
                    ticker=ticker,
                    exchange=exch,
                    provider="yahoo_finance",
                    target=target,  # type: ignore[arg-type]
                    horizon=h,
                    validation_mode="expanding",
                    max_origins=24,
                )
                if target == "adjusted_price" and h == 5:
                    store.save_run(res)
                base_row = next(
                    (r for r in res.model_results if r.model == res.baseline_model), None
                )
                real_results.append(
                    {
                        "ticker": ticker,
                        "symbol": sym,
                        "target": target,
                        "horizon": h,
                        "observations": res.data_quality.observations,
                        "start_date": res.data_quality.start_date,
                        "end_date": res.data_quality.end_date,
                        "origins_evaluated": res.origins_evaluated,
                        "overall_trust_status": res.overall_trust_status,
                        "baseline_model": res.baseline_model,
                        "headline": res.headline_conclusion,
                        "models": [
                            {
                                "model": r.model,
                                "trust_status": r.trust_status,
                                "price_rmse": r.price_metrics.rmse if r.price_metrics else None,
                                "price_mase": r.price_metrics.mase if r.price_metrics else None,
                                "return_rmse": r.return_metrics.rmse if r.return_metrics else None,
                                "dir_acc": r.return_metrics.directional_accuracy
                                if r.return_metrics
                                else None,
                                "vol_qlike": r.volatility_metrics.qlike
                                if r.volatility_metrics
                                else None,
                                "cov_80": r.interval_metrics.coverage_80
                                if r.interval_metrics
                                else None,
                                "cov_95": r.interval_metrics.coverage_95
                                if r.interval_metrics
                                else None,
                                "dm_p_holm": r.dm_test.holm_adjusted_p_value if r.dm_test else None,
                            }
                            for r in res.model_results
                        ],
                        "data_sha256": res.data_quality.provenance.data_sha256
                        if res.data_quality.provenance
                        else None,
                        "baseline_cov_95": base_row.interval_metrics.coverage_95
                        if base_row and base_row.interval_metrics
                        else None,
                    }
                )
                print(
                    f"REAL  {ticker:<10} | {target:<14} | h={h:<2} | obs={res.data_quality.observations:<4} "
                    f"| origins={res.origins_evaluated:<2} | {res.overall_trust_status}"
                )

    elapsed = round(time.perf_counter() - t0, 2)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": "phase-3-forecast-integrity",
        "zero_cost_compliant": True,
        "llm_used": False,
        "elapsed_seconds": elapsed,
        "synthetic_correctness_note": "Synthetic series validate code correctness ONLY; not real-market forecasting claims.",
        "synthetic_results": synthetic_results,
        "real_market_results": real_results,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nReport written to {REPORT_PATH} in {elapsed}s")


if __name__ == "__main__":
    main()
