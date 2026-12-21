"""MarketDataProvider abstraction & YahooDevProvider (development/Preview ONLY, unlicensed)."""

import math
from abc import ABC, abstractmethod
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from curl_cffi import requests as cffi_requests

from app.core.config import settings
from app.forecast_integrity.calendar import NSE_HOLIDAYS
from app.forecast_integrity.corporate_actions import apply_corporate_action_guard
from app.markets.schemas import (
    FreshnessState,
    HistoryRange,
    MarketHistoryPoint,
    MarketHistoryResponse,
    MarketQuote,
    MarketSearchResult,
)
from app.research.registry import get_company, load_companies
from app.securities.api import get_security_store

IST = ZoneInfo("Asia/Kolkata")
DEV_NOTICE = "Development data source (Yahoo Finance via yfinance), not licensed for commercial redistribution."

INDEX_DEFINITIONS: list[dict[str, str]] = [
    {"symbol": "NIFTY50", "yahoo_symbol": "^NSEI", "name": "NIFTY 50", "exchange": "NSE"},
    {"symbol": "SENSEX", "yahoo_symbol": "^BSESN", "name": "S&P BSE SENSEX", "exchange": "BSE"},
    {"symbol": "NIFTYBANK", "yahoo_symbol": "^NSEBANK", "name": "NIFTY BANK", "exchange": "NSE"},
    {"symbol": "INDIAVIX", "yahoo_symbol": "^INDIAVIX", "name": "INDIA VIX", "exchange": "NSE"},
]
INDEX_BY_KEY = {d["symbol"]: d for d in INDEX_DEFINITIONS}

RANGE_TO_YF: dict[HistoryRange, tuple[str, int]] = {
    "1W": ("1mo", 5),
    "1M": ("3mo", 22),
    "3M": ("6mo", 63),
    "6M": ("1y", 126),
    "1Y": ("2y", 252),
    "3Y": ("5y", 756),
    "5Y": ("5y", 1260),
}
ALL_RANGES: list[HistoryRange] = ["1W", "1M", "3M", "6M", "1Y", "3Y", "5Y"]


def resolve_symbol(raw: str, exchange: str | None = None) -> tuple[str, str, str, str, bool]:
    """Return (canonical_symbol, yahoo_symbol, name, exchange, is_index)."""
    s = raw.strip().upper()
    if s in INDEX_BY_KEY:
        d = INDEX_BY_KEY[s]
        return d["symbol"], d["yahoo_symbol"], d["name"], d["exchange"], True
    for d in INDEX_DEFINITIONS:
        if s == d["yahoo_symbol"].upper():
            return d["symbol"], d["yahoo_symbol"], d["name"], d["exchange"], True
    if s.startswith("^"):
        return s, s, s, "INDEX", True

    base = s.replace(".NS", "").replace(".BO", "")
    # Canonical research registry check first for TATAMOTORS_LEGACY safety
    co = get_company(base)
    if co is not None and co.nse_symbol == "TATAMOTORS_LEGACY":
        return co.nse_symbol, "TMPV.NS", co.legal_issuer, "NSE", False

    # Exchange-aware lookup in the full NSE + BSE security master
    exch_hint = exchange.strip().upper() if exchange else None
    if s.endswith(".BO"):
        exch_hint = exch_hint or "BSE"
    elif s.endswith(".NS"):
        exch_hint = exch_hint or "NSE"
    sec_store = get_security_store()
    sec = sec_store.get_by_symbol(s, exchange=exch_hint)
    if sec is not None:
        canon_sym, yahoo_sym, legal_name, resolved_exch, _isin, _active = (
            sec_store.resolve_to_yahoo(s, exchange=exch_hint)
        )
        return canon_sym, yahoo_sym, legal_name, resolved_exch, False

    if co is not None:
        yahoo_sym = s if s.endswith((".NS", ".BO")) else f"{co.nse_symbol}.NS"
        exch = "BSE" if yahoo_sym.endswith(".BO") else "NSE"
        return co.nse_symbol, yahoo_sym, co.legal_issuer, exch, False
    if s.endswith(".BO"):
        return base, s, base, "BSE", False
    if s.endswith(".NS"):
        return base, s, base, "NSE", False
    if "." in s:
        return s, s, s, "GLOBAL", False
    if exch_hint == "BSE":
        return base, f"{base}.BO", base, "BSE", False
    return base, f"{base}.NS", base, "NSE", False


def _clean_float(val: object) -> float | None:
    try:
        f = float(val)  # type: ignore[arg-type]
        return round(f, 4) if math.isfinite(f) else None
    except Exception:
        return None


def _pct_return(series: pd.Series, lookback: int) -> float | None:
    if len(series) <= lookback:
        return None
    cur = _clean_float(series.iloc[-1])
    prev = _clean_float(series.iloc[-1 - lookback])
    if cur is None or prev is None or prev <= 0:
        return None
    return round(((cur / prev) - 1.0) * 100.0, 2)


def compute_freshness(
    obs_dt_ist: datetime | None, *, now_ist: datetime | None = None
) -> FreshnessState:
    """Compute freshness strictly from observation timestamp vs NSE hours/calendar."""
    if obs_dt_ist is None:
        return "Unavailable"
    now = now_ist or datetime.now(IST)
    obs = obs_dt_ist.astimezone(IST)
    obs_date_str = obs.date().isoformat()
    age_days = (now.date() - obs.date()).days

    if age_days == 0:
        # Daily candles from yfinance never justify "Live"; label Delayed during market hours, EOD after.
        if now.weekday() < 5 and now.date().isoformat() not in NSE_HOLIDAYS:
            if time(9, 15) <= now.time() <= time(15, 30):
                return "Delayed"
        return "End-of-day"
    if age_days <= 3:
        # Account for weekends / single holiday gap between sessions
        trading_gap = sum(
            1
            for offset in range(1, age_days + 1)
            if (obs.date() + pd.Timedelta(days=offset)).weekday() < 5
            and (obs.date() + pd.Timedelta(days=offset)).isoformat() not in NSE_HOLIDAYS
        )
        if trading_gap <= 1 and obs_date_str not in NSE_HOLIDAYS:
            return "End-of-day"
        return "Historical"
    if age_days <= 14:
        return "Historical"
    return "Stale"


def _to_ist_datetime(idx_val: object) -> datetime | None:
    try:
        ts = pd.Timestamp(idx_val)
        if ts.tzinfo is None:
            ts = ts.tz_localize(timezone.utc)
        return ts.tz_convert(IST).to_pydatetime()
    except Exception:
        return None


def _normalize_frame(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = out.columns.get_level_values(0)
    if "Close" not in out.columns:
        return pd.DataFrame()
    out = out.dropna(subset=["Close"])
    out = out[out["Close"].apply(lambda x: _clean_float(x) is not None and float(x) > 0)]
    out = out.sort_index()
    return out


class MarketDataProvider(ABC):
    provider_name: str
    commercial_use_licensed: bool

    @abstractmethod
    def fetch_quote(self, raw_symbol: str) -> MarketQuote: ...

    @abstractmethod
    def fetch_history(
        self, raw_symbol: str, range_key: HistoryRange, exchange: str | None = None
    ) -> MarketHistoryResponse: ...

    @abstractmethod
    def search(self, query: str) -> list[MarketSearchResult]: ...


class YahooDevProvider(MarketDataProvider):
    """Development/Preview market-data adapter backed by yfinance (NOT commercially licensed)."""

    provider_name = "yahoo_dev_yfinance"
    commercial_use_licensed = False

    def __init__(self) -> None:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            yf.set_tz_cache_location(str(settings.data_dir / "yfinance"))
        except Exception:
            pass

    def _download_daily(self, yahoo_symbol: str, period: str = "6mo") -> pd.DataFrame:
        with cffi_requests.Session(impersonate="chrome", timeout=10) as session:
            tkr = yf.Ticker(yahoo_symbol, session=session)
            df = tkr.history(period=period, interval="1d", auto_adjust=False, timeout=10)
            return _normalize_frame(df)

    def _build_quote_from_frame(
        self,
        *,
        symbol: str,
        yahoo_symbol: str,
        name: str,
        exchange: str,
        is_index: bool,
        df: pd.DataFrame,
        market_cap: float | None = None,
    ) -> MarketQuote:
        co = None if is_index else get_company(symbol)
        sec = None if is_index else get_security_store().get_by_symbol(symbol, exchange=exchange)
        ca_note: str | None = None
        if not is_index and not df.empty:
            df, ca_warns, _ = apply_corporate_action_guard(symbol, df)
            if ca_warns:
                ca_note = ca_warns[0]
            df = _normalize_frame(df)

        if df.empty:
            return MarketQuote(
                symbol=symbol,
                yahoo_symbol=yahoo_symbol,
                name=name,
                exchange=exchange,
                sector=co.sector if co else (sec.sector if sec else None),
                industry=co.industry if co else (sec.industry if sec else None),
                isin=co.isin if co else (sec.isin if sec else None),
                is_index=is_index,
                is_active=co.is_active if co else (sec.is_active if sec else True),
                provider=self.provider_name,
                freshness="Unavailable",
                commercial_use_licensed=self.commercial_use_licensed,
                official_ir_url=co.official_ir_url if co else None,
                corporate_action_note=ca_note,
                error="No valid observations returned by provider.",
            )

        closes = df["Close"].astype(float)
        latest = _clean_float(closes.iloc[-1])
        prev = _clean_float(closes.iloc[-2]) if len(closes) >= 2 else None
        daily_chg = round(latest - prev, 2) if (latest is not None and prev is not None) else None
        daily_pct = (
            round(((latest / prev) - 1.0) * 100.0, 2)
            if (latest is not None and prev is not None and prev > 0)
            else None
        )
        vol = (
            _clean_float(df["Volume"].iloc[-1]) if "Volume" in df.columns and not is_index else None
        )
        if vol is not None and vol <= 0:
            vol = None

        obs_ist = _to_ist_datetime(df.index[-1])
        spark = [
            round(float(v), 2) for v in closes.tail(30).tolist() if _clean_float(v) is not None
        ]

        return MarketQuote(
            symbol=symbol,
            yahoo_symbol=yahoo_symbol,
            name=name,
            exchange=exchange,
            sector=co.sector if co else (sec.sector if sec else None),
            industry=co.industry if co else (sec.industry if sec else None),
            isin=co.isin if co else (sec.isin if sec else None),
            is_index=is_index,
            is_active=co.is_active if co else (sec.is_active if sec else True),
            currency="INR" if (exchange in {"NSE", "BSE", "NSE/BSE"} or is_index) else "USD",
            price=round(latest, 2) if latest is not None else None,
            previous_close=round(prev, 2) if prev is not None else None,
            daily_change=daily_chg,
            daily_change_pct=daily_pct,
            return_1w_pct=_pct_return(closes, 5),
            return_1m_pct=_pct_return(closes, 21),
            return_3m_pct=_pct_return(closes, 63),
            market_cap=market_cap,
            volume=vol,
            sparkline=spark,
            as_of_ist=obs_ist.isoformat() if obs_ist else None,
            provider=self.provider_name,
            freshness=compute_freshness(obs_ist),
            commercial_use_licensed=self.commercial_use_licensed,
            official_ir_url=co.official_ir_url if co else None,
            corporate_action_note=ca_note,
        )

    def fetch_quote(self, raw_symbol: str) -> MarketQuote:
        symbol, yahoo_symbol, name, exchange, is_index = resolve_symbol(raw_symbol)
        co = None if is_index else get_company(symbol)
        sec = None if is_index else get_security_store().get_by_symbol(symbol, exchange=exchange)
        try:
            df = self._download_daily(yahoo_symbol, period="6mo")
            mcap: float | None = None
            if not is_index and not df.empty:
                try:
                    with cffi_requests.Session(impersonate="chrome", timeout=10) as session:
                        fi = yf.Ticker(yahoo_symbol, session=session).fast_info
                        raw_mc = (
                            fi.get("marketCap")
                            if hasattr(fi, "get")
                            else getattr(fi, "market_cap", None)
                        )
                    mc = _clean_float(raw_mc)
                    if mc is not None and mc > 0:
                        mcap = round(mc, 0)
                except Exception:
                    mcap = None
            return self._build_quote_from_frame(
                symbol=symbol,
                yahoo_symbol=yahoo_symbol,
                name=name,
                exchange=exchange,
                is_index=is_index,
                df=df,
                market_cap=mcap,
            )
        except Exception as exc:
            return MarketQuote(
                symbol=symbol,
                yahoo_symbol=yahoo_symbol,
                name=name,
                exchange=exchange,
                sector=co.sector if co else (sec.sector if sec else None),
                industry=co.industry if co else (sec.industry if sec else None),
                isin=co.isin if co else (sec.isin if sec else None),
                is_index=is_index,
                is_active=co.is_active if co else (sec.is_active if sec else True),
                provider=self.provider_name,
                freshness="Unavailable",
                commercial_use_licensed=self.commercial_use_licensed,
                official_ir_url=co.official_ir_url if co else None,
                error=f"Provider fetch failed: {type(exc).__name__}",
            )

    def fetch_history(
        self, raw_symbol: str, range_key: HistoryRange, exchange: str | None = None
    ) -> MarketHistoryResponse:
        symbol, yahoo_symbol, name, exch, is_index = resolve_symbol(raw_symbol, exchange=exchange)
        exchange = exch
        yf_period, take_rows = RANGE_TO_YF[range_key]
        warnings: list[str] = []
        try:
            df = self._download_daily(yahoo_symbol, period=yf_period)
            if not is_index and not df.empty:
                df, ca_warns, _ = apply_corporate_action_guard(symbol, df)
                warnings.extend(ca_warns)
                df = _normalize_frame(df)
            if df.empty:
                return MarketHistoryResponse(
                    symbol=symbol,
                    yahoo_symbol=yahoo_symbol,
                    name=name,
                    exchange=exchange,
                    range=range_key,
                    interval="1d",
                    is_intraday=False,
                    supported_ranges=[],
                    freshness="Unavailable",
                    provider=self.provider_name,
                    commercial_use_licensed=self.commercial_use_licensed,
                    warnings=warnings,
                    error="No historical observations returned by provider.",
                )

            available_rows = len(df)
            supported = [
                rk
                for rk in ALL_RANGES
                if available_rows
                >= max(2, min(RANGE_TO_YF[rk][1], 5) if rk == "1W" else RANGE_TO_YF[rk][1] // 2)
            ]
            if range_key not in supported and available_rows >= 2:
                supported.append(range_key)

            sliced = df.tail(take_rows)
            points: list[MarketHistoryPoint] = []
            for idx_val, row in sliced.iterrows():
                obs = _to_ist_datetime(idx_val)
                close_v = _clean_float(row.get("Close"))
                if obs is None or close_v is None:
                    continue
                vol_v = (
                    _clean_float(row.get("Volume")) if "Volume" in row and not is_index else None
                )
                points.append(
                    MarketHistoryPoint(
                        date=obs.date().isoformat(),
                        open=_clean_float(row.get("Open")),
                        high=_clean_float(row.get("High")),
                        low=_clean_float(row.get("Low")),
                        close=round(close_v, 2),
                        volume=vol_v if (vol_v is not None and vol_v > 0) else None,
                    )
                )
            latest_ist = _to_ist_datetime(sliced.index[-1]) if not sliced.empty else None
            if len(df) < take_rows:
                warnings.append(
                    f"Provider returned {len(df)} trading session(s), fewer than requested {range_key} window."
                )
            return MarketHistoryResponse(
                symbol=symbol,
                yahoo_symbol=yahoo_symbol,
                name=name,
                exchange=exchange,
                currency="INR" if (exchange in {"NSE", "BSE", "NSE/BSE"} or is_index) else "USD",
                range=range_key,
                interval="1d",
                is_intraday=False,
                supported_ranges=supported,
                points=points,
                as_of_ist=latest_ist.isoformat() if latest_ist else None,
                freshness=compute_freshness(latest_ist),
                provider=self.provider_name,
                commercial_use_licensed=self.commercial_use_licensed,
                warnings=warnings,
            )
        except Exception as exc:
            return MarketHistoryResponse(
                symbol=symbol,
                yahoo_symbol=yahoo_symbol,
                name=name,
                exchange=exchange,
                range=range_key,
                interval="1d",
                is_intraday=False,
                supported_ranges=[],
                freshness="Unavailable",
                provider=self.provider_name,
                commercial_use_licensed=self.commercial_use_licensed,
                warnings=warnings,
                error=f"History fetch failed: {type(exc).__name__}",
            )

    def search(self, query: str) -> list[MarketSearchResult]:
        q = query.strip().lower()
        if not q:
            return []
        results: list[MarketSearchResult] = []
        seen: set[str] = set()
        # Query full NSE + BSE security master first
        sec_hits, _total = get_security_store().search(query, limit=12)
        for sec in sec_hits:
            sym = sec.nse_symbol or sec.bse_symbol or sec.security_id
            if sym in seen:
                continue
            ys = (
                sec.listings[0].yahoo_symbol
                if sec.listings
                else (f"{sym}.BO" if sec.exchange == "BSE" else f"{sym}.NS")
            )
            results.append(
                MarketSearchResult(
                    symbol=sym,
                    yahoo_symbol=ys,
                    name=sec.legal_name,
                    exchange=sec.exchange,
                    sector=sec.sector,
                    isin=sec.isin,
                    in_research_corpus=sec.research_coverage.in_research_corpus,
                    is_active=sec.is_active,
                    provider="finquant_security_master",
                )
            )
            seen.add(sym)
        # Supplement with canonical registry only if missed
        for co in load_companies():
            if co.nse_symbol in seen:
                continue
            haystack = " ".join([co.nse_symbol, co.legal_issuer, co.sector, *co.aliases]).lower()
            if q in haystack:
                ys = "TMPV.NS" if co.nse_symbol == "TATAMOTORS_LEGACY" else f"{co.nse_symbol}.NS"
                results.append(
                    MarketSearchResult(
                        symbol=co.nse_symbol,
                        yahoo_symbol=ys,
                        name=co.legal_issuer,
                        exchange=co.exchange,
                        sector=co.sector,
                        isin=co.isin,
                        in_research_corpus=True,
                        is_active=co.is_active,
                        provider="finquant_registry",
                    )
                )
                seen.add(co.nse_symbol)
        # Supplement with Yahoo Search only if local master returned fewer than 3 matches
        if len(results) < 3:
            try:
                quotes = yf.Search(query, max_results=6, news_count=0).quotes
                for item in quotes:
                    ys = str(item.get("symbol") or "").upper()
                    if not ys:
                        continue
                    base = ys.replace(".NS", "").replace(".BO", "")
                    if base in seen:
                        continue
                    exch = str(item.get("exchange") or "").upper()
                    results.append(
                        MarketSearchResult(
                            symbol=base if ys.endswith((".NS", ".BO")) else ys,
                            yahoo_symbol=ys,
                            name=str(item.get("longname") or item.get("shortname") or ys),
                            exchange="NSE"
                            if ys.endswith(".NS")
                            else ("BSE" if ys.endswith(".BO") else exch or "GLOBAL"),
                            sector=item.get("sector"),
                            in_research_corpus=False,
                            is_active=True,
                            provider=self.provider_name,
                        )
                    )
                    seen.add(base)
            except Exception:
                pass
        return results[:12]
