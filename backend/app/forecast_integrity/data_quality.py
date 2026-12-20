"""Point-in-time market data validation & synthetic test-series generators (zero leakage)."""

import hashlib
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from app.forecast_integrity.schemas import MarketDataProvenance, MarketDataQualityReport


def _series_checksum(dates: list[str], values: np.ndarray) -> str:
    h = hashlib.sha256()
    for d, v in zip(dates, values):
        h.update(f"{d}:{v:.8f}|".encode())
    return h.hexdigest()


def validate_market_series(
    frame: pd.DataFrame,
    *,
    symbol: str,
    exchange: str = "NSE",
    provider: str = "yahoo_finance",
    min_observations: int = 80,
    now: datetime | None = None,
) -> tuple[pd.Series, MarketDataQualityReport]:
    """Validate Adjusted Close price series strictly without future-based repair.

    Distinguishes short weekday/holiday absences from large missing gaps (>=5 business days).
    Never forward-fills target values across large gaps.
    """
    errors: list[str] = []
    flags: list[str] = []
    if frame is None or frame.empty:
        return pd.Series(dtype=float), MarketDataQualityReport(
            valid=False,
            observations=0,
            errors=["Empty market data frame."],
        )

    col = (
        "Adj Close"
        if "Adj Close" in frame.columns
        else ("Close" if "Close" in frame.columns else None)
    )
    if col is None:
        return pd.Series(dtype=float), MarketDataQualityReport(
            valid=False,
            observations=0,
            errors=["Missing 'Adj Close' or 'Close' column."],
        )
    if col == "Close":
        flags.append(
            "Using unadjusted 'Close' because 'Adj Close' is absent; split/dividend effects may bias returns."
        )

    if not isinstance(frame.index, pd.DatetimeIndex):
        return pd.Series(dtype=float), MarketDataQualityReport(
            valid=False,
            observations=0,
            errors=["Market history index must be a DatetimeIndex."],
        )

    tz_info = str(frame.index.tz) if frame.index.tz is not None else "tz_naive_exchange_local"
    norm_idx = (
        frame.index.tz_localize(None).normalize()
        if frame.index.tz is not None
        else frame.index.normalize()
    )
    s = pd.Series(
        pd.to_numeric(frame[col], errors="coerce").to_numpy(dtype=float), index=norm_idx, name=col
    )

    dup_count = int(s.index.duplicated().sum())
    if dup_count:
        errors.append(f"Found {dup_count} duplicate session timestamp(s); no silent deduplication.")
    non_mono = int((pd.Series(s.index).diff().dt.total_seconds().dropna() <= 0).sum())
    if non_mono:
        flags.append(f"Found {non_mono} non-monotonic timestamp transition(s).")

    today = (now or datetime.now(timezone.utc)).date()
    if len(s) and s.index[-1].date() > today:
        errors.append(
            f"Future observation detected: {s.index[-1].date().isoformat()} > {today.isoformat()}."
        )

    # Drop only trailing all-NaN placeholder row explicitly (never silently impute interior gaps)
    if len(s) and np.isnan(s.iloc[-1]):
        flags.append(f"Excluded trailing NaN placeholder dated {s.index[-1].date().isoformat()}.")
        s = s.iloc[:-1]

    missing_count = int(s.isna().sum())
    if missing_count:
        errors.append(
            f"Contains {missing_count} missing/NaN observation(s); no forward-fill applied."
        )

    finite_vals = s.dropna().to_numpy()
    non_pos = int((finite_vals <= 0).sum())
    if non_pos:
        errors.append(f"Found {non_pos} non-positive price observation(s).")

    if len(s) < min_observations:
        errors.append(f"Insufficient observations: {len(s)} < required {min_observations}.")

    # Check weekday gaps: distinguish holiday/short gaps (1-4 biz days) from large gaps (>=5 biz days)
    holiday_gaps = 0
    large_gaps: list[dict] = []
    if len(s) >= 2:
        unique_sorted = s.index.sort_values().unique()
        for prev_d, cur_d in zip(unique_sorted[:-1], unique_sorted[1:]):
            bdays = len(pd.bdate_range(prev_d, cur_d)) - 2
            if bdays <= 0:
                continue
            if bdays >= 5:
                large_gaps.append(
                    {
                        "from": prev_d.date().isoformat(),
                        "to": cur_d.date().isoformat(),
                        "missing_business_days": int(bdays),
                    }
                )
            else:
                holiday_gaps += int(bdays)
        if large_gaps:
            flags.append(
                f"Detected {len(large_gaps)} large gap(s) >=5 business days (review for halts/missing data)."
            )
        if holiday_gaps:
            flags.append(
                f"{holiday_gaps} short weekday absence(s) (1-4 bdays; likely exchange holidays)."
            )

    # Detect extreme single-day discontinuities (|log return| > 0.35 ~ possible unadjusted split/action)
    discontinuities: list[dict] = []
    if missing_count == 0 and non_pos == 0 and len(s) >= 2:
        log_r = np.diff(np.log(s.to_numpy()))
        for idx_r in np.where(np.abs(log_r) > 0.35)[0]:
            discontinuities.append(
                {
                    "date": s.index[idx_r + 1].date().isoformat(),
                    "log_return": round(float(log_r[idx_r]), 4),
                    "note": "Possible unadjusted split, demerger, bonus issue, or data error.",
                }
            )
        if discontinuities:
            flags.append(
                f"Detected {len(discontinuities)} extreme single-session jump(s) (|log return| > 0.35)."
            )

    stale = int((today - s.index[-1].date()).days) if len(s) else 0
    if stale > 7:
        flags.append(f"Latest observation is {stale} calendar days old; series may be stale.")

    start_iso = s.index[0].date().isoformat() if len(s) else None
    end_iso = s.index[-1].date().isoformat() if len(s) else None
    prov = None
    if len(s) and start_iso and end_iso and missing_count == 0:
        dates_iso = [d.date().isoformat() for d in s.index]
        prov = MarketDataProvenance(
            provider=provider,
            symbol=symbol,
            exchange=exchange,
            retrieved_at=datetime.now(timezone.utc).isoformat(),
            start_date=start_iso,
            end_date=end_iso,
            adjustment_method="split_and_dividend_adjusted_close"
            if col == "Adj Close"
            else "unadjusted_close",
            data_sha256=_series_checksum(dates_iso, s.to_numpy()),
            observations=len(s),
        )

    report = MarketDataQualityReport(
        valid=(len(errors) == 0),
        observations=len(s),
        start_date=start_iso,
        end_date=end_iso,
        duplicate_timestamps=dup_count,
        non_monotonic_count=non_mono,
        non_positive_prices=non_pos,
        missing_observations=missing_count,
        holiday_or_short_gaps=holiday_gaps,
        large_gaps=large_gaps,
        extreme_discontinuities=discontinuities,
        stale_days=stale,
        timezone_info=tz_info,
        quality_flags=flags,
        errors=errors,
        provenance=prov,
    )
    return s, report


# --- Synthetic Series Generators (STRICTLY for implementation correctness testing!) ---


def make_synthetic_series(
    kind: str,
    n: int = 320,
    seed: int = 42,
    start: str = "2024-01-02",
) -> pd.DataFrame:
    """Generate labeled synthetic OHLCV-style Adjusted Close series for unit/validation tests."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start=start, periods=n)
    if kind == "random_walk":
        rets = rng.normal(0.0, 0.015, size=n)
        prices = 100.0 * np.exp(np.cumsum(rets))
    elif kind == "trend":
        rets = 0.002 + rng.normal(0.0, 0.008, size=n)
        prices = 100.0 * np.exp(np.cumsum(rets))
    elif kind == "seasonality":
        t = np.arange(n)
        prices = (
            100.0 + 0.05 * t + 6.0 * np.sin(2 * np.pi * t / 20.0) + rng.normal(0.0, 0.6, size=n)
        )
    elif kind == "structural_break":
        r1 = rng.normal(0.001, 0.01, size=n // 2)
        r2 = rng.normal(-0.003, 0.025, size=n - n // 2)
        prices = 100.0 * np.exp(np.cumsum(np.concatenate([r1, r2])))
    elif kind == "heteroskedasticity":
        sig = np.linspace(0.005, 0.04, n)
        rets = rng.normal(0.0, sig)
        prices = 100.0 * np.exp(np.cumsum(rets))
    elif kind == "missing_obs":
        rets = rng.normal(0.0, 0.012, size=n)
        prices = 100.0 * np.exp(np.cumsum(rets))
        prices[n // 2] = np.nan
    elif kind == "outliers":
        rets = rng.normal(0.0, 0.01, size=n)
        rets[n // 3] = 0.50
        prices = 100.0 * np.exp(np.cumsum(rets))
    else:
        raise ValueError(f"Unknown synthetic series kind: {kind}")

    prices = np.where(np.isnan(prices), np.nan, np.maximum(prices, 0.5))
    return pd.DataFrame({"Adj Close": prices, "Close": prices}, index=idx)
