"""Typed FastAPI router for Phase 3 Forecast Integrity & Honest Statistical Validation."""

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.config import is_vercel_runtime
from app.core.exceptions import AnalysisError
from app.data.market_data import YahooProvider
from app.forecast_integrity.calendar import CALENDAR_VERSION
from app.forecast_integrity.corporate_actions import CORPORATE_ACTION_RULES
from app.forecast_integrity.engine import CODE_VERSION, run_walk_forward_validation
from app.forecast_integrity.models import BASELINE_MODELS, CANDIDATE_MODELS
from app.forecast_integrity.schemas import (
    ForecastRunRequest,
    ForecastValidateRequest,
    ForecastValidationResponse,
)
from app.forecast_integrity.store import DEFAULT_FORECAST_DB, ForecastAuditStore

router = APIRouter(prefix="/api/forecast", tags=["forecast-integrity"])


@lru_cache
def get_forecast_store() -> ForecastAuditStore:
    return ForecastAuditStore(None if is_vercel_runtime() else DEFAULT_FORECAST_DB)


@lru_cache
def get_market_provider() -> YahooProvider:
    return YahooProvider()


def _resolve_yahoo_symbol(ticker: str) -> tuple[str, str]:
    t = ticker.strip().upper()
    if "." in t:
        exch = "NSE" if t.endswith(".NS") else ("BSE" if t.endswith(".BO") else "EXCHANGE")
        return t, exch
    # Default Indian pilot symbols to NSE (.NS) unless clearly US equity
    if t in {"RELIANCE", "HDFCBANK", "INFY", "TCS", "TMPV", "TMCV"}:
        return f"{t}.NS", "NSE"
    return t, "US/GLOBAL"


@router.get("/status")
def forecast_status(store: ForecastAuditStore = Depends(get_forecast_store)):
    return {
        "status": "ok",
        "phase": "phase-3.1-forecast-validation",
        "code_version": CODE_VERSION,
        "calendar_version": CALENDAR_VERSION,
        "zero_cost_compliant": True,
        "llm_used": False,
        "corporate_action_rules_count": len(CORPORATE_ACTION_RULES),
        "targets": ["adjusted_price", "log_return", "volatility"],
        "horizons_trading_days": [1, 5, 20, 60],
        "validation_modes": ["expanding", "rolling", "holdout"],
        "baseline_models": BASELINE_MODELS,
        "candidate_models": CANDIDATE_MODELS,
        "trust_statuses": [
            "BASELINE_ONLY",
            "OUTPERFORMS_BASELINE",
            "NO_DEMONSTRATED_EDGE",
            "INSUFFICIENT_DATA",
            "VALIDATION_FAILED",
        ],
        "persistence_path_configured": store.path is not None,
    }


@router.post("/validate", response_model=ForecastValidationResponse)
def validate_forecast(
    req: ForecastValidateRequest,
    provider: YahooProvider = Depends(get_market_provider),
    store: ForecastAuditStore = Depends(get_forecast_store),
):
    symbol, exchange = _resolve_yahoo_symbol(req.ticker)
    try:
        bundle = provider.fetch(symbol, req.period, optional=False)
    except AnalysisError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    res = run_walk_forward_validation(
        bundle.history,
        ticker=req.ticker,
        exchange=exchange,
        provider="yahoo_finance",
        target=req.target,
        horizon=req.horizon,
        validation_mode=req.validation_mode,
        rolling_window=req.rolling_window or 160,
        models=req.models or None,
        seasonal_period=req.seasonal_period,
        max_origins=req.max_origins,
    )
    store.save_run(res)
    return res


@router.post("/run", response_model=ForecastValidationResponse)
def run_forecast(
    req: ForecastRunRequest,
    provider: YahooProvider = Depends(get_market_provider),
    store: ForecastAuditStore = Depends(get_forecast_store),
):
    """Run forecast for a requested model paired fairly against its baseline."""
    val_req = ForecastValidateRequest(
        ticker=req.ticker,
        target=req.target,
        horizon=req.horizon,
        validation_mode=req.validation_mode,
        period=req.period,
        models=[req.model],
    )
    return validate_forecast(val_req, provider=provider, store=store)


@router.get("/history/{ticker}")
def forecast_history(
    ticker: str,
    limit: int = Query(default=20, ge=1, le=100),
    store: ForecastAuditStore = Depends(get_forecast_store),
):
    t = ticker.upper()
    runs = store.history(t, limit=limit)
    return {"ticker": t, "total": len(runs), "runs": runs}


@router.get("/evaluation/{ticker}")
def forecast_evaluation(
    ticker: str,
    store: ForecastAuditStore = Depends(get_forecast_store),
):
    latest = store.latest(ticker.upper())
    if latest is None:
        raise HTTPException(
            status_code=404,
            detail=f"No persisted forecast validation run found for {ticker.upper()}. Run POST /api/forecast/validate first.",
        )
    return latest.model_dump(mode="json")


@router.get("/baselines/{ticker}")
def forecast_baselines(
    ticker: str,
    store: ForecastAuditStore = Depends(get_forecast_store),
):
    latest = store.latest(ticker.upper())
    if latest is None:
        return {
            "ticker": ticker.upper(),
            "baseline_models": BASELINE_MODELS,
            "latest_run": None,
            "note": "No validation run persisted yet for this ticker.",
        }
    return {
        "ticker": ticker.upper(),
        "baseline_model": latest.baseline_model,
        "overall_trust_status": latest.overall_trust_status,
        "headline_conclusion": latest.headline_conclusion,
        "baselines": [r.model_dump(mode="json") for r in latest.model_results if r.is_baseline],
        "candidates": [
            r.model_dump(mode="json") for r in latest.model_results if not r.is_baseline
        ],
    }


@router.get("/diagnostics/{ticker}")
def forecast_diagnostics(
    ticker: str,
    store: ForecastAuditStore = Depends(get_forecast_store),
):
    latest = store.latest(ticker.upper())
    if latest is None:
        raise HTTPException(
            status_code=404,
            detail=f"No persisted forecast validation run found for {ticker.upper()}.",
        )
    return {
        "ticker": ticker.upper(),
        "run_id": latest.run_id,
        "data_quality": latest.data_quality.model_dump(mode="json"),
        "diagnostics": {
            r.model: r.diagnostics.model_dump(mode="json") if r.diagnostics else None
            for r in latest.model_results
        },
        "regimes": {
            r.model: [rg.model_dump(mode="json") for rg in r.regimes] for r in latest.model_results
        },
    }
