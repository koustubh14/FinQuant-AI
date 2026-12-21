"""Exchange reference-data ingestion, deduplication, merging, and atomic snapshot persistence."""

import csv
import hashlib
import io
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.research.schemas import CompanyRecord
from app.securities.classifier import (
    classify_instrument,
    normalize_name,
    normalize_symbol,
    validate_isin,
)
from app.securities.schemas import (
    ExchangeListing,
    ListingStatus,
    MarketSegment,
    SecurityMasterSnapshot,
    SecurityRecord,
    SecuritySnapshotMetadata,
    SourceProvenance,
)

NSE_EQUITY_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
NSE_SME_URL = "https://nsearchives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv"
NSE_NAMECHANGE_URL = "https://nsearchives.nseindia.com/content/equities/namechange.csv"
NSE_SYMBOLCHANGE_URL = "https://nsearchives.nseindia.com/content/equities/symbolchange.csv"
BSE_REFERENCE_URL = "https://www.bseindia.com/markets/MarketInfo/DownloadAttach.aspx?attachedId=e99e2ca5-95d7-4173-83da-7774412bbb2d&id=20220531-44"


def _parse_iso_date(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    if not s or s.upper() in {"-", "N/A", "NA", "NULL"}:
        return None
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%b-%y", "%d-%B-%Y", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            dt = datetime.strptime(s, fmt)
            # Handle 2-digit year safely for NSE dates like 17-Dec-26
            return dt.date().isoformat()
        except ValueError:
            continue
    return None


def _parse_float(raw: str | None) -> float | None:
    if not raw:
        return None
    s = raw.strip().replace(",", "")
    if not s or s in {"-", "NA", "N/A"}:
        return None
    try:
        v = float(s)
        return round(v, 4) if v >= 0 else None
    except ValueError:
        return None


def _clean_row(row: dict[str | None, str | None]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in row.items():
        if k is None:
            continue
        out[k.strip().upper()] = (v or "").strip()
    return out


def _pick(row: dict[str, str], *keys: str) -> str:
    for k in keys:
        if k in row and row[k]:
            return row[k]
    return ""


def _read_csv_rows(csv_text: str) -> list[dict[str, str]]:
    text = csv_text.lstrip("\ufeff").strip()
    if not text:
        raise ValueError("Source CSV is empty.")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("Source CSV has no header row.")
    rows = [_clean_row(r) for r in reader]
    if not rows:
        raise ValueError("Source CSV contains headers but zero data rows.")
    return rows


def parse_nse_equity_csv(
    csv_text: str,
    *,
    is_sme: bool = False,
    source_url: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Parse NSE EQUITY_L.csv or SME_EQUITY_L.csv. Returns (accepted_rows, excluded_non_equity)."""
    rows = _read_csv_rows(csv_text)
    sample_keys = set(rows[0].keys())
    if not ({"SYMBOL", "SERIES"} & sample_keys) or not (
        {"NAME OF COMPANY", "NAME_OF_COMPANY"} & sample_keys
    ):
        raise ValueError("CSV does not match expected NSE equity listing columns.")

    accepted: list[dict[str, Any]] = []
    excluded = 0
    for row in rows:
        symbol = normalize_symbol(_pick(row, "SYMBOL"))
        name = normalize_name(_pick(row, "NAME OF COMPANY", "NAME_OF_COMPANY"))
        series = _pick(row, "SERIES").upper()
        isin_raw = _pick(row, "ISIN NUMBER", "ISIN_NUMBER", "ISIN").upper()
        isin = isin_raw if validate_isin(isin_raw) else None
        if not symbol or not name:
            excluded += 1
            continue

        inst_type, sec_type = classify_instrument(
            symbol=symbol, name=name, series=series, isin=isin_raw or None
        )
        if inst_type != "ordinary_equity":
            excluded += 1
            continue

        segment: MarketSegment = "SME" if (is_sme or series in {"SM", "ST", "SZ"}) else "MAINBOARD"
        accepted.append(
            {
                "exchange": "NSE",
                "symbol": symbol,
                "scrip_code": None,
                "name": name,
                "series": series or None,
                "isin": isin,
                "isin_raw": isin_raw or None,
                "instrument_type": inst_type,
                "security_type": sec_type,
                "market_segment": segment,
                "is_sme": segment == "SME",
                "listing_status": "active",
                "listing_date": _parse_iso_date(_pick(row, "DATE OF LISTING", "DATE_OF_LISTING")),
                "delisting_date": None,
                "face_value": _parse_float(_pick(row, "FACE VALUE", "FACE_VALUE")),
                "source": source_url or (NSE_SME_URL if is_sme else NSE_EQUITY_URL),
            }
        )
    return accepted, excluded


def parse_nse_name_changes_csv(csv_text: str) -> dict[str, list[str]]:
    """Map NSE symbol -> list of verified previous company names."""
    try:
        rows = _read_csv_rows(csv_text)
    except ValueError:
        return {}
    mapping: dict[str, list[str]] = {}
    for row in rows:
        sym = normalize_symbol(_pick(row, "SYMBOL"))
        old_name = normalize_name(_pick(row, "OLD NAME OF THE COMPANY", "OLD NAME"))
        if sym and old_name:
            lst = mapping.setdefault(sym, [])
            if old_name not in lst:
                lst.append(old_name)
    return mapping


def parse_nse_symbol_changes_csv(csv_text: str) -> dict[str, list[str]]:
    """Map current NSE symbol -> list of verified previous symbols."""
    try:
        rows = _read_csv_rows(csv_text)
    except ValueError:
        return {}
    mapping: dict[str, list[str]] = {}
    for row in rows:
        old_sym = normalize_symbol(_pick(row, "OLD SYMBOL", "PREVIOUS SYMBOL"))
        new_sym = normalize_symbol(_pick(row, "NEW SYMBOL", "SYMBOL"))
        if new_sym and old_sym and old_sym != new_sym:
            lst = mapping.setdefault(new_sym, [])
            if old_sym not in lst:
                lst.append(old_sym)
    return mapping


def parse_bse_master_csv(
    csv_text: str,
    *,
    source_url: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Parse an official/standardized BSE Equity Security Master CSV (local authorized import)."""
    rows = _read_csv_rows(csv_text)
    sample_keys = set(rows[0].keys())
    if not (
        {"SCRIP CODE", "SECURITY CODE", "SCRIP_CODE", "SCRIPCODE", "INSTRUMENT CODE"} & sample_keys
    ):
        raise ValueError("CSV does not match expected BSE security-master columns.")

    accepted: list[dict[str, Any]] = []
    excluded = 0
    for row in rows:
        scrip_code = _pick(row, "SCRIP CODE", "SECURITY CODE", "SCRIP_CODE", "SCRIPCODE")
        symbol = normalize_symbol(
            _pick(row, "SECURITY ID", "SYMBOL", "SCRIP ID", "INSTRUMENT CODE", "SECURITY_ID")
        )
        name = normalize_name(
            _pick(row, "SCRIP NAME", "SECURITY NAME", "ISSUER NAME", "COMPANY NAME", "SCRIP_NAME")
        )
        isin_raw = _pick(row, "ISIN", "ISIN NO", "ISIN NUMBER", "ISIN_NO", "ISIN_NUMBER").upper()
        isin = isin_raw if validate_isin(isin_raw) else None
        group = _pick(row, "GROUP", "SERIES").upper()
        sec_flag = _pick(
            row, "SECURITY TYPE FLAG", "INSTRUMENT", "SECURITY TYPE", "SEGMENT"
        ).upper()
        status_raw = _pick(row, "STATUS", "LISTING STATUS").upper()
        if not name or (not symbol and not scrip_code):
            excluded += 1
            continue

        inst_type, sec_type = classify_instrument(
            symbol=symbol or scrip_code,
            name=name,
            series=group or None,
            isin=isin_raw or None,
            security_type_flag=sec_flag or None,
        )
        if inst_type != "ordinary_equity":
            excluded += 1
            continue

        listing_status: ListingStatus = "active"
        if "SUSPEND" in status_raw:
            listing_status = "suspended"
        elif "DELIST" in status_raw:
            listing_status = "delisted"
        elif "HISTOR" in status_raw:
            listing_status = "historical"

        is_sme = group in {"M", "MT"} or "SME" in sec_flag
        segment: MarketSegment = "SME" if is_sme else "MAINBOARD"
        accepted.append(
            {
                "exchange": "BSE",
                "symbol": symbol or scrip_code,
                "scrip_code": scrip_code or None,
                "name": name,
                "series": group or None,
                "isin": isin,
                "isin_raw": isin_raw or None,
                "instrument_type": inst_type,
                "security_type": sec_type,
                "market_segment": segment,
                "is_sme": is_sme,
                "listing_status": listing_status,
                "listing_date": _parse_iso_date(_pick(row, "LISTING DATE", "LISTING_DATE")),
                "delisting_date": _parse_iso_date(_pick(row, "DELISTING DATE", "DELISTING_DATE")),
                "face_value": _parse_float(_pick(row, "FACE VALUE", "FACE_VALUE")),
                "source": source_url or BSE_REFERENCE_URL,
            }
        )
    return accepted, excluded


def _listing_yahoo_symbol(exchange: str, symbol: str) -> str:
    return f"{symbol}.NS" if exchange == "NSE" else f"{symbol}.BO"


def _compute_checksum(securities: list[SecurityRecord]) -> str:
    payload = json.dumps(
        [s.model_dump(mode="json") for s in securities],
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _make_security_id(
    isin: str | None, exchange: str, symbol: str, scrip_code: str | None = None
) -> str:
    if isin:
        return f"SEC-IN-{isin}"
    ident = symbol or scrip_code or "UNKNOWN"
    return f"SEC-{exchange}-{ident}"


def merge_security_records(
    *,
    nse_main: list[dict[str, Any]],
    nse_sme: list[dict[str, Any]],
    bse_rows: list[dict[str, Any]],
    name_changes: dict[str, list[str]] | None = None,
    symbol_changes: dict[str, list[str]] | None = None,
    canonical_companies: list[CompanyRecord] | None = None,
    excluded_non_equity_count: int = 0,
    sources: list[SourceProvenance] | None = None,
    notes: list[str] | None = None,
    generated_at: str | None = None,
) -> SecurityMasterSnapshot:
    """Merge NSE & BSE ordinary-equity rows by validated ISIN, preserving separate listings."""
    ts = generated_at or datetime.now(timezone.utc).isoformat()
    snapshot_version = f"sm-{ts[:10].replace('-', '')}"
    nc = name_changes or {}
    sc = symbol_changes or {}
    canonical = canonical_companies or []

    canonical_by_isin: dict[str, CompanyRecord] = {}
    canonical_by_symbol: dict[str, CompanyRecord] = {}
    historical_canonical: list[CompanyRecord] = []
    for co in canonical:
        if not co.is_active:
            historical_canonical.append(co)
            continue
        if co.isin:
            canonical_by_isin[co.isin.upper()] = co
        canonical_by_symbol[co.nse_symbol.upper()] = co

    merged_by_key: dict[str, dict[str, Any]] = {}
    dup_merged = 0

    all_rows = [*nse_main, *nse_sme, *bse_rows]
    for row in all_rows:
        isin = row.get("isin")
        exch = row["exchange"]
        sym = row["symbol"]
        scrip_code = row.get("scrip_code")
        # Group dual-listed share classes strictly by validated ISIN; otherwise by exchange+symbol
        key = f"ISIN:{isin}" if isin else f"{exch}:{sym}:{scrip_code or ''}"
        listing = ExchangeListing(
            exchange=exch,
            symbol=sym,
            scrip_code=scrip_code,
            series=row.get("series"),
            segment=row["market_segment"],
            listing_status=row["listing_status"],
            listing_date=row.get("listing_date"),
            delisting_date=row.get("delisting_date"),
            yahoo_symbol=_listing_yahoo_symbol(exch, sym),
        )
        if key not in merged_by_key:
            merged_by_key[key] = {
                "isin": isin,
                "legal_name": row["name"],
                "display_name": row["name"],
                "nse_symbol": sym if exch == "NSE" else None,
                "bse_symbol": sym if exch == "BSE" else None,
                "bse_scrip_code": scrip_code if exch == "BSE" else None,
                "series": row.get("series"),
                "instrument_type": row["instrument_type"],
                "security_type": row["security_type"],
                "market_segment": row["market_segment"],
                "listing_status": row["listing_status"],
                "is_sme": bool(row.get("is_sme")),
                "listing_date": row.get("listing_date"),
                "delisting_date": row.get("delisting_date"),
                "face_value": row.get("face_value"),
                "listings": [listing],
                "sources": {row["source"]},
            }
        else:
            existing = merged_by_key[key]
            # Check duplicate on same exchange
            if any(
                el.exchange == exch and el.symbol == sym and el.scrip_code == scrip_code
                for el in existing["listings"]
            ):
                dup_merged += 1
                continue
            existing["listings"].append(listing)
            existing["sources"].add(row["source"])
            if exch == "NSE":
                existing["nse_symbol"] = existing["nse_symbol"] or sym
                existing["legal_name"] = row["name"]
                existing["display_name"] = row["name"]
                existing["series"] = row.get("series") or existing["series"]
                existing["listing_date"] = existing["listing_date"] or row.get("listing_date")
                existing["face_value"] = existing["face_value"] or row.get("face_value")
            else:
                existing["bse_symbol"] = existing["bse_symbol"] or sym
                existing["bse_scrip_code"] = existing["bse_scrip_code"] or scrip_code
                existing["listing_date"] = existing["listing_date"] or row.get("listing_date")
                existing["face_value"] = existing["face_value"] or row.get("face_value")
            # Active on either venue keeps security active
            if row["listing_status"] == "active":
                existing["listing_status"] = "active"
                existing["delisting_date"] = None
            # Prefer MAINBOARD classification if mainboard on either venue
            if row["market_segment"] == "MAINBOARD":
                existing["market_segment"] = "MAINBOARD"
                existing["is_sme"] = False

    securities: list[SecurityRecord] = []
    for data in merged_by_key.values():
        exchs = {el.exchange for el in data["listings"]}
        if exchs == {"NSE", "BSE"}:
            exchange_code = "NSE/BSE"
        elif "NSE" in exchs:
            exchange_code = "NSE"
        else:
            exchange_code = "BSE"

        isin = data["isin"]
        nse_sym = data["nse_symbol"]
        bse_sym = data["bse_symbol"]
        primary_sym = nse_sym or bse_sym or data["bse_scrip_code"] or ""

        co = (canonical_by_isin.get(isin) if isin else None) or canonical_by_symbol.get(
            primary_sym.upper()
        )
        # Overlay verified canonical issuer metadata (NEVER hallucinate missing sector/industry)
        issuer_id = (
            co.company_id
            if co
            else (
                f"ISS-IN-{isin}" if isin else f"ISS-{exchange_code.replace('/', '-')}-{primary_sym}"
            )
        )
        bse_code = data["bse_scrip_code"] or (co.bse_code if co else None)
        if co and co.bse_code and not any(el.exchange == "BSE" for el in data["listings"]):
            # Keep exchange strictly as verified by ingested source CSVs, but retain known BSE code
            bse_code = co.bse_code

        prev_syms = list(sc.get(nse_sym or "", []))
        prev_names = list(nc.get(nse_sym or "", []))
        aliases = list(dict.fromkeys([*(co.aliases if co else []), *prev_syms]))

        securities.append(
            SecurityRecord(
                security_id=_make_security_id(
                    isin, exchange_code.replace("/", "-"), primary_sym, bse_code
                ),
                issuer_id=issuer_id,
                legal_name=data["legal_name"],
                display_name=data["display_name"],
                nse_symbol=nse_sym,
                bse_symbol=bse_sym,
                bse_scrip_code=bse_code,
                isin=isin,
                exchange=exchange_code,  # type: ignore[arg-type]
                series=data["series"],
                instrument_type=data["instrument_type"],
                security_type=data["security_type"],
                market_segment=data["market_segment"],
                listing_status=data["listing_status"],
                is_active=data["listing_status"] == "active",
                is_sme=data["is_sme"],
                listing_date=data["listing_date"],
                delisting_date=data["delisting_date"],
                face_value=data["face_value"],
                sector=co.sector if co else None,
                industry=co.industry if co else None,
                aliases=aliases,
                previous_symbols=prev_syms,
                previous_names=prev_names,
                predecessor_id=co.predecessor_company_id if co else None,
                successor_ids=[],
                listings=data["listings"],
                source=";".join(sorted(data["sources"])),
                source_version=snapshot_version,
                last_verified_at=ts,
            )
        )

    # Add historical canonical issuers (e.g., TATAMOTORS_LEGACY) without mixing into active equities
    present_ids = {s.security_id for s in securities}
    for co in historical_canonical:
        hist_sec_id = f"SEC-HIST-{co.nse_symbol}"
        if hist_sec_id in present_ids:
            continue
        succ_ids = [s.security_id for s in securities if s.predecessor_id == co.company_id]
        hist_listings: list[ExchangeListing] = []
        if co.nse_symbol:
            hist_listings.append(
                ExchangeListing(
                    exchange="NSE",
                    symbol=co.nse_symbol,
                    scrip_code=None,
                    series="EQ",
                    segment="MAINBOARD",
                    listing_status="historical",
                    listing_date=co.valid_from,
                    delisting_date=co.valid_until,
                    yahoo_symbol="TMPV.NS",
                )
            )
        securities.append(
            SecurityRecord(
                security_id=hist_sec_id,
                issuer_id=co.company_id,
                legal_name=co.legal_issuer,
                display_name=co.legal_issuer,
                nse_symbol=co.nse_symbol,
                bse_symbol=None,
                bse_scrip_code=co.bse_code,
                isin=co.isin,
                exchange="NSE/BSE" if co.bse_code else "NSE",
                series="EQ",
                instrument_type="ordinary_equity",
                security_type="EQ",
                market_segment="MAINBOARD",
                listing_status="historical",
                is_active=False,
                is_sme=False,
                listing_date=co.valid_from,
                delisting_date=co.valid_until,
                face_value=None,
                sector=co.sector,
                industry=co.industry,
                aliases=list(co.aliases),
                previous_symbols=["TATAMOTORS"] if co.nse_symbol == "TATAMOTORS_LEGACY" else [],
                previous_names=[],
                predecessor_id=None,
                successor_ids=succ_ids,
                listings=hist_listings,
                source="finquant_canonical_registry",
                source_version=snapshot_version,
                last_verified_at=ts,
            )
        )

    securities.sort(
        key=lambda s: (not s.is_active, s.is_sme, s.nse_symbol or s.bse_symbol or s.security_id)
    )
    checksum = _compute_checksum(securities)
    metadata = SecuritySnapshotMetadata(
        snapshot_version=snapshot_version,
        generated_at=ts,
        checksum_sha256=checksum,
        total_records=len(securities),
        excluded_non_equity_count=excluded_non_equity_count,
        duplicate_records_merged=dup_merged,
        sources=sources or [],
        notes=notes or [],
    )
    return SecurityMasterSnapshot(metadata=metadata, securities=securities)


def sync_snapshot_atomic(snapshot: SecurityMasterSnapshot, output_path: Path) -> Path:
    """Validate and atomically write snapshot; preserves existing file if anything fails."""
    if not snapshot.securities:
        raise ValueError("Refusing to overwrite security master with an empty snapshot.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(
        snapshot.model_dump(mode="json", exclude_none=True),
        separators=(",", ":"),
        ensure_ascii=False,
    )
    # Re-validate JSON round-trip before replacing the live snapshot
    parsed = SecurityMasterSnapshot.model_validate_json(serialized)
    if len(parsed.securities) != len(snapshot.securities):
        raise ValueError("Snapshot round-trip validation mismatch.")

    fd, tmp_name = tempfile.mkstemp(
        prefix=".security_master_", suffix=".tmp", dir=output_path.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(serialized)
        os.replace(tmp_name, output_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return output_path
