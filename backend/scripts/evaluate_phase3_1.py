"""Phase 3.1 live 5-year NSE benchmark (100+ out-of-sample origins + corporate-action isolation)."""

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.data.market_data import YahooProvider  # noqa: E402
from app.forecast_integrity.calendar import CALENDAR_VERSION  # noqa: E402
from app.forecast_integrity.engine import run_walk_forward_validation  # noqa: E402
from app.forecast_integrity.store import DEFAULT_FORECAST_DB, ForecastAuditStore  # noqa: E402

REPORT_PATH = ROOT / "evaluations" / "reports" / "phase3_1_eval_report.json"


def main() -> None:
    t0 = time.perf_counter()
    provider = YahooProvider()
    store = ForecastAuditStore(DEFAULT_FORECAST_DB)
    results = []

    universe = [
        ("RELIANCE", "RELIANCE.NS", "NSE"),
        ("HDFCBANK", "HDFCBANK.NS", "NSE"),
        ("INFY", "INFY.NS", "NSE"),
        ("TCS", "TCS.NS", "NSE"),
        ("TMPV", "TMPV.NS", "NSE"),  # Strictly isolated >= 2025-10-14!
        ("TMCV", "TMCV.NS", "NSE"),  # Verified listing >= 2025-11-12!
        ("TATAMOTORS_LEGACY", "TMPV.NS", "NSE"),  # Strictly isolated <= 2025-10-13!
    ]

    for ticker, sym, exch in universe:
        bundle = provider.fetch(sym, "5y", optional=False)
        for target, horizons in [
            ("adjusted_price", [1, 5, 20, 60]),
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
                    max_origins=120,
                )
                if target == "adjusted_price" and h == 5:
                    store.save_run(res)
                base_row = next(
                    (r for r in res.model_results if r.model == res.baseline_model), None
                )
                winners = [
                    r.model for r in res.model_results if r.trust_status == "OUTPERFORMS_BASELINE"
                ]
                results.append(
                    {
                        "ticker": ticker,
                        "source_symbol": sym,
                        "target": target,
                        "horizon": h,
                        "observations": res.data_quality.observations,
                        "start_date": res.data_quality.start_date,
                        "end_date": res.data_quality.end_date,
                        "rows_excluded_ca": res.corporate_action_metadata.get("rows_excluded", 0),
                        "origins_evaluated": res.origins_evaluated,
                        "overall_trust_status": res.overall_trust_status,
                        "baseline_model": res.baseline_model,
                        "winners": winners,
                        "sample_size_warning": res.sample_size_warning,
                        "corporate_action_warnings": res.corporate_action_warnings,
                        "calibration_comparison": (
                            base_row.calibration_comparison if base_row else []
                        ),
                        "baseline_rmse": (
                            base_row.price_metrics.rmse
                            if base_row and base_row.price_metrics
                            else (
                                base_row.return_metrics.rmse
                                if base_row and base_row.return_metrics
                                else (
                                    base_row.volatility_metrics.rmse
                                    if base_row and base_row.volatility_metrics
                                    else None
                                )
                            )
                        ),
                    }
                )
                print(
                    f"{ticker:<18} | {target:<14} | h={h:<2} | obs={res.data_quality.observations:<4} "
                    f"| excl={res.corporate_action_metadata.get('rows_excluded', 0):<4} "
                    f"| origins={res.origins_evaluated:<3} | {res.overall_trust_status} | win={winners}"
                )

    elapsed = round(time.perf_counter() - t0, 2)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": "phase-3.1-forecast-validation",
        "calendar_version": CALENDAR_VERSION,
        "zero_cost_compliant": True,
        "llm_used": False,
        "elapsed_seconds": elapsed,
        "results": results,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nPhase 3.1 report written to {REPORT_PATH} in {elapsed}s")


if __name__ == "__main__":
    main()
