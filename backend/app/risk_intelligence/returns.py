"""Return-series abstraction reusing Phase 3.1 corporate-action isolation & NSE calendar."""

import hashlib
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from app.forecast_integrity.calendar import CALENDAR_VERSION
from app.forecast_integrity.corporate_actions import apply_corporate_action_guard
from app.risk_intelligence.schemas import PriceBasis, ReturnDefinition, RiskProvenance


def extract_clean_price_series(
    frame: pd.DataFrame,
    *,
    ticker: str,
    price_basis: PriceBasis = "adjusted_close",
) -> tuple[pd.Series, list[str]]:
    """Extract validated, corporate-action-isolated price series (zero silent forward-fill)."""
    guarded, ca_warnings, _ = apply_corporate_action_guard(ticker, frame)
    warnings = list(ca_warnings)

    if guarded is None or guarded.empty:
        raise ValueError(f"No valid price observations for {ticker} after corporate-action guard.")

    if price_basis == "raw_close":
        col = "Close"
    else:
        col = "Adj Close" if "Adj Close" in guarded.columns else "Close"
        if col == "Close":
            warnings.append(
                f"{ticker}: 'Adj Close' unavailable; fell back to raw 'Close' (unadjusted for dividends/splits)."
            )

    if col not in guarded.columns:
        raise ValueError(f"Missing column '{col}' for {ticker}.")

    idx = (
        guarded.index.tz_localize(None).normalize()
        if isinstance(guarded.index, pd.DatetimeIndex) and guarded.index.tz is not None
        else guarded.index.normalize()
    )
    s = pd.Series(
        pd.to_numeric(guarded[col], errors="coerce").to_numpy(dtype=float), index=idx, name=ticker
    )
    if s.index.duplicated().any():
        raise ValueError(f"{ticker}: duplicate session timestamps detected.")
    if len(s) and np.isnan(s.iloc[-1]):
        warnings.append(
            f"{ticker}: excluded trailing NaN placeholder dated {s.index[-1].date().isoformat()}."
        )
        s = s.iloc[:-1]
    if s.isna().any():
        missing = int(s.isna().sum())
        raise ValueError(
            f"{ticker}: {missing} missing price observation(s); no silent forward-fill."
        )
    if (s <= 0).any():
        raise ValueError(f"{ticker}: non-positive price observations detected.")
    if len(s) < 30:
        raise ValueError(f"{ticker}: insufficient observations ({len(s)} < 30).")

    # Detect large discontinuities (|log return| > 0.35)
    log_r = np.diff(np.log(s.to_numpy()))
    jumps = int(np.sum(np.abs(log_r) > 0.35))
    if jumps:
        warnings.append(
            f"{ticker}: detected {jumps} extreme single-session jump(s) (|log return| > 0.35); check corporate actions."
        )
    return s, warnings


def compute_returns(prices: pd.Series, definition: ReturnDefinition = "simple") -> pd.Series:
    """Compute simple, log, or price returns explicitly without mixing definitions."""
    if definition == "log":
        return np.log(prices).diff().dropna()
    # Both simple & price return use pct_change on the selected price_basis column
    return prices.pct_change(fill_method=None).dropna()


def compute_multi_horizon_returns(
    prices: pd.Series,
    horizon: int,
    definition: ReturnDefinition = "simple",
) -> pd.Series:
    """Empirical aggregated multi-session returns (overlapping) — NOT naive sqrt(h) scaling."""
    if horizon == 1:
        return compute_returns(prices, definition)
    if definition == "log":
        return (np.log(prices) - np.log(prices.shift(horizon))).dropna()
    return prices.pct_change(periods=horizon, fill_method=None).dropna()


def build_provenance(
    *,
    symbols: list[str],
    exchange: str,
    provider: str,
    index: pd.DatetimeIndex,
    values: np.ndarray,
    return_definition: ReturnDefinition,
    price_basis: PriceBasis,
    ca_warnings: list[str],
) -> RiskProvenance:
    h = hashlib.sha256()
    flat = np.asarray(values, dtype=float).ravel()
    h.update(",".join(symbols).encode())
    for v in flat[:5000]:
        h.update(f"|{v:.8f}".encode())
    return RiskProvenance(
        provider=provider,
        symbols=symbols,
        exchange=exchange,
        retrieved_at=datetime.now(timezone.utc).isoformat(),
        start_date=index[0].date().isoformat() if len(index) else None,
        end_date=index[-1].date().isoformat() if len(index) else None,
        observations=int(len(index)),
        return_definition=return_definition,
        price_basis=price_basis,
        calendar_version=CALENDAR_VERSION,
        data_sha256=h.hexdigest(),
        corporate_action_warnings=ca_warnings,
    )
