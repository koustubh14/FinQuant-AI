"""Typed FastAPI router for Phase 4 Statistical Risk & Portfolio Intelligence."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException

from app.core.config import is_vercel_runtime
from app.core.exceptions import AnalysisError
from app.data.market_data import YahooProvider
from app.forecast_integrity.calendar import CALENDAR_VERSION
from app.risk_intelligence.asset_risk import CODE_VERSION, analyze_asset_risk
from app.risk_intelligence.backtest import backtest_var_es
from app.risk_intelligence.portfolio import (
    align_portfolio_returns,
    analyze_portfolio_risk,
    normalize_holdings,
)
from app.risk_intelligence.rebalancing import simulate_portfolio_path
from app.risk_intelligence.schemas import (
    AssetRiskRequest,
    AssetRiskResponse,
    PortfolioHolding,
    PortfolioRiskRequest,
    PortfolioRiskResponse,
    PortfolioValidateRequest,
    StressTestRequest,
    VaRBacktestResult,
)
from app.risk_intelligence.store import DEFAULT_RISK_DB, RiskAuditStore
from app.risk_intelligence.stress import run_stress_tests
from app.securities.api import get_security_store

router = APIRouter(prefix="/api/risk", tags=["risk-intelligence"])


@lru_cache
def get_risk_store() -> RiskAuditStore:
    return RiskAuditStore(None if is_vercel_runtime() else DEFAULT_RISK_DB)


@lru_cache
def get_risk_provider() -> YahooProvider:
    return YahooProvider()


def _to_yahoo(ticker: str, exchange: str | None = None) -> tuple[str, str]:
    t = ticker.strip().upper()
    if t.startswith("^"):
        return t, "NSE" if t == "^NSEI" else ("BSE" if t == "^BSESN" else "INDEX")
    if t.endswith(".NS"):
        return t, "NSE"
    if t.endswith(".BO"):
        return t, "BSE"
    if "." in t:
        return t, "EXCHANGE"
    exch_pref = (exchange or "").strip().upper() or None
    sec_store = get_security_store()
    sec = sec_store.get_by_symbol(t, exchange=exch_pref)
    if sec is not None:
        _canon, yahoo_sym, _name, resolved_exch, _isin, _active = sec_store.resolve_to_yahoo(
            t, exchange=exch_pref
        )
        return yahoo_sym, resolved_exch
    if exch_pref == "BSE":
        return f"{t}.BO", "BSE"
    if exch_pref == "NSE":
        return f"{t}.NS", "NSE"
    return t, "US/GLOBAL"


def _fetch_portfolio_frames(
    provider: YahooProvider,
    holdings: list[PortfolioHolding],
    period: str,
    *,
    max_workers: int = 4,
    batch_timeout: float = 45.0,
) -> dict:
    """Fetch holding histories with bounded concurrency and clear unavailable-symbol errors."""
    frames = {}
    errors: dict[str, str] = {}
    if not holdings:
        return frames
    with ThreadPoolExecutor(max_workers=min(max_workers, len(holdings))) as pool:
        future_map = {}
        for h in holdings:
            sym, _ = _to_yahoo(h.ticker, h.exchange)
            future_map[pool.submit(provider.fetch, sym, period, False)] = h.ticker
        try:
            for fut in as_completed(future_map, timeout=batch_timeout):
                tkr = future_map[fut]
                try:
                    frames[tkr] = fut.result().history
                except Exception as exc:
                    errors[tkr] = f"{tkr}: {exc}"
        except TimeoutError:
            for fut, tkr in future_map.items():
                if tkr not in frames and tkr not in errors:
                    errors[tkr] = f"{tkr}: provider request timed out"
    if errors:
        detail = "Historical price data unavailable for: " + "; ".join(
            errors[k] for k in sorted(errors)
        )
        raise AnalysisError(detail, "market_data_unavailable", 422)
    return frames


@router.get("/status")
def risk_status():
    return {
        "status": "ok",
        "phase": "phase-4-risk-intelligence",
        "code_version": CODE_VERSION,
        "calendar_version": CALENDAR_VERSION,
        "zero_cost_compliant": True,
        "llm_used": False,
        "return_definitions": ["simple", "log", "price"],
        "cov_estimators": ["sample", "ledoit_wolf"],
        "var_methods": ["historical", "gaussian", "student_t", "ewma"],
        "horizons_days": [1, 5, 20],
        "confidence_levels": [0.95, 0.99],
    }


@router.get("/benchmarks")
def risk_benchmarks():
    return {
        "benchmarks": [
            {"symbol": "^NSEI", "name": "NIFTY 50 Index", "exchange": "NSE", "currency": "INR"},
            {"symbol": "^BSESN", "name": "S&P BSE SENSEX", "exchange": "BSE", "currency": "INR"},
            {"symbol": "^GSPC", "name": "S&P 500 Index", "exchange": "US", "currency": "USD"},
        ],
        "note": "Risk-free rates are NEVER fabricated; supply annual_risk_free_rate explicitly.",
    }


@router.post("/asset/analyze", response_model=AssetRiskResponse)
def risk_asset_analyze(
    req: AssetRiskRequest,
    provider: YahooProvider = Depends(get_risk_provider),
    store: RiskAuditStore = Depends(get_risk_store),
):
    sym, exch = _to_yahoo(req.ticker)
    try:
        bundle = provider.fetch(sym, req.period, optional=False)
        bench_df = None
        if req.benchmark_ticker:
            bsym, _ = _to_yahoo(req.benchmark_ticker)
            bench_df = provider.fetch(bsym, req.period, optional=False).history
        res = analyze_asset_risk(
            bundle.history,
            ticker=req.ticker,
            exchange=exch,
            provider="yahoo_finance",
            return_definition=req.return_definition,
            price_basis=req.price_basis,
            annualization_factor=req.annualization_factor,
            annual_risk_free_rate=req.annual_risk_free_rate,
            benchmark_frame=bench_df,
            benchmark_symbol=req.benchmark_ticker,
            bootstrap_resamples=req.bootstrap_resamples,
        )
    except AnalysisError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    store.save(
        res.analysis_id,
        "asset",
        [req.ticker],
        res.provenance.data_sha256,
        res.model_dump(mode="json"),
    )
    return res


@router.post("/portfolio/analyze", response_model=PortfolioRiskResponse)
def risk_portfolio_analyze(
    req: PortfolioRiskRequest,
    provider: YahooProvider = Depends(get_risk_provider),
    store: RiskAuditStore = Depends(get_risk_store),
):
    try:
        frames = _fetch_portfolio_frames(provider, req.holdings, req.period)
        res = analyze_portfolio_risk(
            frames,
            req.holdings,
            cash_weight=req.cash_weight,
            return_definition=req.return_definition,
            price_basis=req.price_basis,
            cov_estimator=req.cov_estimator,
            annual_risk_free_rate=req.annual_risk_free_rate,
            allow_short_or_leverage=req.allow_short_or_leverage,
        )
    except AnalysisError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    store.save(
        res.analysis_id,
        "portfolio",
        list(res.normalized_weights.keys()),
        res.provenance.data_sha256,
        res.model_dump(mode="json"),
    )
    return res


@router.post("/portfolio/contributions")
def risk_portfolio_contributions(
    req: PortfolioRiskRequest,
    provider: YahooProvider = Depends(get_risk_provider),
    store: RiskAuditStore = Depends(get_risk_store),
):
    res = risk_portfolio_analyze(req, provider=provider, store=store)
    return {
        "analysis_id": res.analysis_id,
        "portfolio_volatility_annualized": res.portfolio_volatility_annualized,
        "contributions_sum": res.contributions_sum,
        "reconciliation_diff": res.reconciliation_diff,
        "reconciled": res.reconciled,
        "contributions": [c.model_dump(mode="json") for c in res.contributions],
        "covariance": res.covariance.model_dump(mode="json"),
        "concentration": res.concentration.model_dump(mode="json"),
    }


@router.post("/portfolio/stress")
def risk_portfolio_stress(
    req: StressTestRequest,
    provider: YahooProvider = Depends(get_risk_provider),
):
    try:
        norm_w, _, warns = normalize_holdings(req.holdings, cash_weight=req.cash_weight)
        frames = _fetch_portfolio_frames(provider, req.holdings, req.period)
        ret_df, _, align_warns = align_portfolio_returns(frames)
        out = run_stress_tests(
            ret_df,
            req.holdings,
            norm_w,
            scenarios=req.hypothetical_scenarios or None,
            reverse_target_loss=req.reverse_stress_target_loss,
        )
        out["warnings"] = warns + align_warns
        return out
    except AnalysisError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/portfolio/validate", response_model=VaRBacktestResult)
def risk_portfolio_validate(
    req: PortfolioValidateRequest,
    provider: YahooProvider = Depends(get_risk_provider),
):
    try:
        norm_w, _, _ = normalize_holdings(req.holdings, cash_weight=req.cash_weight)
        frames = _fetch_portfolio_frames(provider, req.holdings, req.period)
        ret_df, _, _ = align_portfolio_returns(frames)
        import numpy as np

        w_vec = np.array([norm_w[t] for t in ret_df.columns], dtype=float)
        port_r = ret_df.to_numpy(dtype=float) @ w_vec
        dates = [d.date().isoformat() for d in ret_df.index]
        return backtest_var_es(
            port_r,
            dates,
            train_window=req.train_window,
            confidence_level=req.confidence_level,
            method=req.method,
        )
    except AnalysisError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/history/{analysis_id}")
def risk_history(
    analysis_id: str,
    store: RiskAuditStore = Depends(get_risk_store),
):
    rec = store.get(analysis_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Risk analysis ID not found: {analysis_id}")
    return rec


@router.post("/portfolio/compare-rebalancing")
def risk_portfolio_compare_rebalancing(
    req: PortfolioRiskRequest,
    provider: YahooProvider = Depends(get_risk_provider),
):
    """Compare BUY_AND_HOLD, MONTHLY, QUARTERLY, and CONSTANT_WEIGHT gross vs net."""
    try:
        norm_w, cash_w, warns = normalize_holdings(
            req.holdings,
            cash_weight=req.cash_weight,
            allow_short_or_leverage=req.allow_short_or_leverage,
        )
        frames = _fetch_portfolio_frames(provider, req.holdings, req.period)
        ret_df, _, align_warns = align_portfolio_returns(
            frames, return_definition=req.return_definition, price_basis=req.price_basis
        )
        modes = ["BUY_AND_HOLD", "MONTHLY_REBALANCE", "QUARTERLY_REBALANCE", "CONSTANT_WEIGHT"]
        comparisons = [
            simulate_portfolio_path(
                ret_df,
                norm_w,
                cash_weight=cash_w,
                mode=m,  # type: ignore[arg-type]
                annual_cash_return=req.annual_cash_return,
                transaction_cost_bps=req.transaction_cost_bps,
                slippage_bps=req.slippage_bps,
            )
            for m in modes
        ]
        return {
            "tickers": list(ret_df.columns),
            "observations": len(ret_df),
            "window_start": ret_df.index[0].date().isoformat(),
            "window_end": ret_df.index[-1].date().isoformat(),
            "cash_return_assumption": req.annual_cash_return,
            "transaction_cost_bps": req.transaction_cost_bps,
            "slippage_bps": req.slippage_bps,
            "comparisons": comparisons,
            "warnings": warns + align_warns,
        }
    except AnalysisError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
