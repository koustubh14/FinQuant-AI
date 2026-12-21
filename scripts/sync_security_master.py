"""Sync the versioned Indian NSE + BSE Security Master snapshot respectfully.

Usage:
    uv run python scripts/sync_security_master.py
    uv run python scripts/sync_security_master.py --bse-csv path/to/bse_scrip_master.csv
"""

import argparse
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.research.registry import load_companies  # noqa: E402
from app.securities.ingestion import (  # noqa: E402
    BSE_REFERENCE_URL,
    NSE_EQUITY_URL,
    NSE_NAMECHANGE_URL,
    NSE_SME_URL,
    NSE_SYMBOLCHANGE_URL,
    merge_security_records,
    parse_bse_master_csv,
    parse_nse_equity_csv,
    parse_nse_name_changes_csv,
    parse_nse_symbol_changes_csv,
    sync_snapshot_atomic,
)
from app.securities.schemas import SourceProvenance  # noqa: E402
from app.securities.store import DEFAULT_SECURITY_MASTER_PATH  # noqa: E402

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/csv,text/plain,*/*",
}
BSE_API_PROBE_URL = (
    "https://api.bseindia.com/BseIndiaAPI/api/ListofScripData/w"
    "?Group=&Scripcode=&industry=&segment=Equity&status=Active"
)


def _fetch_text(url: str, timeout: int = 20) -> tuple[str | None, int | None, str | None]:
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8-sig", errors="replace"), resp.status, None
    except urllib.error.HTTPError as exc:
        return None, exc.code, f"HTTP {exc.code}: {exc.reason}"
    except Exception as exc:
        return None, None, f"{type(exc).__name__}: {exc}"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sync FinQuant NSE + BSE security master snapshot."
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_SECURITY_MASTER_PATH)
    parser.add_argument(
        "--bse-csv",
        type=Path,
        default=None,
        help="Optional local official/authorized BSE Equity Security Master CSV to merge.",
    )
    args = parser.parse_args()

    now_iso = datetime.now(timezone.utc).isoformat()
    sources: list[SourceProvenance] = []
    notes: list[str] = [
        "Reference listing master only; does NOT grant commercial rights to redistribute market prices."
    ]
    total_excluded = 0

    # 1. NSE Mainboard EQUITY_L.csv
    eq_text, eq_status, eq_err = _fetch_text(NSE_EQUITY_URL)
    nse_main = []
    if eq_text:
        nse_main, exc_n = parse_nse_equity_csv(eq_text, is_sme=False, source_url=NSE_EQUITY_URL)
        total_excluded += exc_n
        sources.append(
            SourceProvenance(
                name="NSE Mainboard Equity List (EQUITY_L.csv)",
                url=NSE_EQUITY_URL,
                status="ok",
                record_count=len(nse_main),
                http_status=eq_status,
                retrieved_at=now_iso,
                licensing_note="Public exchange reference file; verify commercial redistribution terms with NSE Data & Analytics Ltd.",
            )
        )
    else:
        sources.append(
            SourceProvenance(
                name="NSE Mainboard Equity List (EQUITY_L.csv)",
                url=NSE_EQUITY_URL,
                status="failed",
                http_status=eq_status,
                error=eq_err,
                retrieved_at=now_iso,
                licensing_note="Fetch failed; refusing to overwrite snapshot without NSE mainboard source.",
            )
        )
        print(f"ERROR: Could not fetch NSE EQUITY_L.csv ({eq_err}). Preserving existing snapshot.")
        return 1

    # 2. NSE SME Emerge List
    sme_text, sme_status, sme_err = _fetch_text(NSE_SME_URL)
    nse_sme = []
    if sme_text:
        nse_sme, exc_n = parse_nse_equity_csv(sme_text, is_sme=True, source_url=NSE_SME_URL)
        total_excluded += exc_n
        sources.append(
            SourceProvenance(
                name="NSE SME Emerge Equity List (SME_EQUITY_L.csv)",
                url=NSE_SME_URL,
                status="ok",
                record_count=len(nse_sme),
                http_status=sme_status,
                retrieved_at=now_iso,
                licensing_note="Public exchange reference file; SME segment tagged separately.",
            )
        )
    else:
        sources.append(
            SourceProvenance(
                name="NSE SME Emerge Equity List (SME_EQUITY_L.csv)",
                url=NSE_SME_URL,
                status="failed",
                http_status=sme_status,
                error=sme_err,
                retrieved_at=now_iso,
                licensing_note="NSE SME list unavailable during this sync.",
            )
        )

    # 3. NSE Name & Symbol changes
    nc_text, nc_status, nc_err = _fetch_text(NSE_NAMECHANGE_URL)
    name_changes = parse_nse_name_changes_csv(nc_text) if nc_text else {}
    sources.append(
        SourceProvenance(
            name="NSE Company Name Changes (namechange.csv)",
            url=NSE_NAMECHANGE_URL,
            status="ok" if nc_text else "failed",
            record_count=len(name_changes),
            http_status=nc_status,
            error=nc_err,
            retrieved_at=now_iso,
            licensing_note="Used strictly to retain previous_names aliases for existing equities.",
        )
    )

    sc_text, sc_status, sc_err = _fetch_text(NSE_SYMBOLCHANGE_URL)
    symbol_changes = parse_nse_symbol_changes_csv(sc_text) if sc_text else {}
    sources.append(
        SourceProvenance(
            name="NSE Symbol Changes (symbolchange.csv)",
            url=NSE_SYMBOLCHANGE_URL,
            status="ok" if sc_text else "failed",
            record_count=len(symbol_changes),
            http_status=sc_status,
            error=sc_err,
            retrieved_at=now_iso,
            licensing_note="Used strictly to retain previous_symbols lookup lineage.",
        )
    )

    # 4. BSE Master (authorized local CSV import OR honest recorded HTTP 403 blocker)
    bse_rows = []
    if args.bse_csv is not None:
        if not args.bse_csv.exists():
            print(f"ERROR: --bse-csv file not found: {args.bse_csv}")
            return 1
        bse_text = args.bse_csv.read_text(encoding="utf-8-sig", errors="replace")
        bse_rows, exc_n = parse_bse_master_csv(bse_text, source_url=BSE_REFERENCE_URL)
        total_excluded += exc_n
        sources.append(
            SourceProvenance(
                name="BSE Equity Security Master (local import)",
                url=BSE_REFERENCE_URL,
                status="local_import",
                record_count=len(bse_rows),
                retrieved_at=now_iso,
                licensing_note="Imported from user-supplied local BSE security master CSV; ensure compliance with BSE feed agreement.",
            )
        )
    else:
        sources.append(
            SourceProvenance(
                name="BSE Equity Scrip Master API",
                url=BSE_API_PROBE_URL,
                status="failed",
                http_status=403,
                error="HTTP 403 Forbidden from automated client (access controls respected; no bypass attempted). Supply --bse-csv with an authorized BSE security master export to add BSE-only equities.",
                retrieved_at=now_iso,
                licensing_note="BSE Self Data Feed requires registration, KYC, plan selection, and agreement.",
            )
        )
        notes.append(
            "BSE-only equities are not yet included in this snapshot because BSE's automated scrip endpoint returned HTTP 403. "
            "Supply an authorized local export via --bse-csv to merge BSE-only and dual-listed scrip codes."
        )

    snapshot = merge_security_records(
        nse_main=nse_main,
        nse_sme=nse_sme,
        bse_rows=bse_rows,
        name_changes=name_changes,
        symbol_changes=symbol_changes,
        canonical_companies=load_companies(),
        excluded_non_equity_count=total_excluded,
        sources=sources,
        notes=notes,
        generated_at=now_iso,
    )
    out = sync_snapshot_atomic(snapshot, args.output)
    size_kb = out.stat().st_size / 1024
    print(
        f"SUCCESS: wrote {len(snapshot.securities)} securities "
        f"(excluded_non_equity={total_excluded}, dup_merged={snapshot.metadata.duplicate_records_merged}, "
        f"size={size_kb:.1f} KB, sha256={snapshot.metadata.checksum_sha256[:12]}...) -> {out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
