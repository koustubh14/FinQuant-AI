"""Corporate-action identity & market-history boundary guards (ZERO silent demerger mixing)."""

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class CorporateActionRule:
    ticker: str
    company_id: str
    exchange: str
    valid_from: str | None  # First clean post-action trading session (inclusive)
    valid_until: str | None  # Last clean pre-action trading session (inclusive)
    predecessor_ticker: str | None
    event_date: str | None
    event_summary: str
    filter_before_valid_from: bool = False


CORPORATE_ACTION_RULES: dict[str, CorporateActionRule] = {
    "TATAMOTORS_LEGACY": CorporateActionRule(
        ticker="TATAMOTORS_LEGACY",
        company_id="IND-TATAMOTORS-LEGACY-INE155A01022",
        exchange="NSE",
        valid_from=None,
        valid_until="2025-10-13",
        predecessor_ticker=None,
        event_date="2025-10-14",
        event_summary="Pre-demerger combined Tata Motors Limited (last cum-demerger session 2025-10-13; ex-demerger cliff -40.15% on 2025-10-14).",
    ),
    "TMPV": CorporateActionRule(
        ticker="TMPV",
        company_id="IND-TMPV-INE155A01022",
        exchange="NSE",
        valid_from="2025-10-14",
        valid_until=None,
        predecessor_ticker="TATAMOTORS_LEGACY",
        event_date="2025-10-14",
        event_summary=(
            "Yahoo Finance maps continuous pre-demerger combined Tata Motors (INE155A01022) history "
            "onto TMPV.NS. Strictly isolated to ex-demerger sessions >= 2025-10-14 to prevent the "
            "-40.15% demerger cliff from contaminating successor-entity forecasts."
        ),
        filter_before_valid_from=True,
    ),
    "TMCV": CorporateActionRule(
        ticker="TMCV",
        company_id="IND-TMCV-INE1TAE01010",
        exchange="NSE",
        valid_from="2025-11-12",
        valid_until=None,
        predecessor_ticker="TATAMOTORS_LEGACY",
        event_date="2025-11-12",
        event_summary=(
            "Post-demerger Commercial Vehicles entity (ISIN INE1TAE01010). Verified NSE trading "
            "history begins 2025-11-12."
        ),
        filter_before_valid_from=True,
    ),
    "HDFCBANK": CorporateActionRule(
        ticker="HDFCBANK",
        company_id="IND-HDFCBANK-INE040A01034",
        exchange="NSE",
        valid_from=None,
        valid_until=None,
        predecessor_ticker=None,
        event_date="2023-07-01",
        event_summary="HDFC Ltd amalgamation effective 2023-07-01; pre- and post-merger fundamentals differ materially.",
    ),
    "RELIANCE": CorporateActionRule(
        ticker="RELIANCE",
        company_id="IND-RELIANCE-INE002A01018",
        exchange="NSE",
        valid_from=None,
        valid_until=None,
        predecessor_ticker=None,
        event_date="2023-07-20",
        event_summary="Jio Financial Services demerger effective 2023-07-20; Yahoo Finance retroactively adjusts historical prices.",
    ),
}


def apply_corporate_action_guard(
    ticker: str,
    frame: pd.DataFrame,
) -> tuple[pd.DataFrame, list[str], dict]:
    """Enforce entity-boundary cutoffs so pre-demerger data NEVER enters successor forecasts."""
    key = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    rule = CORPORATE_ACTION_RULES.get(key)
    warnings: list[str] = []
    meta: dict = {
        "ticker": key,
        "corporate_action_rule_applied": False,
        "rows_excluded": 0,
        "predecessor_ticker": rule.predecessor_ticker if rule else None,
        "event_date": rule.event_date if rule else None,
        "valid_from": rule.valid_from if rule else None,
        "valid_until": rule.valid_until if rule else None,
    }
    if rule is None or frame is None or frame.empty:
        return frame, warnings, meta

    norm_dates = (
        frame.index.tz_localize(None).normalize()
        if frame.index.tz is not None
        else frame.index.normalize()
    )
    out = frame.copy()
    orig_len = len(out)

    if rule.filter_before_valid_from and rule.valid_from:
        cutoff = pd.Timestamp(rule.valid_from)
        mask = norm_dates >= cutoff
        excluded = int((~mask).sum())
        if excluded > 0:
            out = out.loc[mask].copy()
            meta["corporate_action_rule_applied"] = True
            meta["rows_excluded"] = excluded
            warnings.append(
                f"CORPORATE ACTION ISOLATION: excluded {excluded} pre-demerger session(s) before "
                f"{rule.valid_from} for {key}. {rule.event_summary}"
            )
    elif rule.valid_until:
        cutoff = pd.Timestamp(rule.valid_until)
        mask = norm_dates <= cutoff
        excluded = int((~mask).sum())
        if excluded > 0:
            out = out.loc[mask].copy()
            meta["corporate_action_rule_applied"] = True
            meta["rows_excluded"] = excluded
            warnings.append(
                f"HISTORICAL LEGACY ENTITY: excluded {excluded} post-demerger session(s) after "
                f"{rule.valid_until} for {key}. {rule.event_summary}"
            )
    elif rule.event_summary:
        warnings.append(f"Corporate action context: {rule.event_summary}")

    if len(out) != orig_len:
        meta["original_rows"] = orig_len
        meta["retained_rows"] = len(out)
    return out, warnings, meta
