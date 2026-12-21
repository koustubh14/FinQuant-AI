"""Tests for Indian NSE + BSE Security Master ingestion, classification, store, and API."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from app.main import app
from app.securities.classifier import classify_instrument, validate_isin
from app.securities.ingestion import (
    merge_security_records,
    parse_bse_master_csv,
    parse_nse_equity_csv,
    parse_nse_name_changes_csv,
    parse_nse_symbol_changes_csv,
    sync_snapshot_atomic,
)
from app.securities.store import SecurityMasterStore
from fastapi.testclient import TestClient


def test_isin_validation():
    assert validate_isin("INE002A01018") is True  # RELIANCE
    assert validate_isin("INE090A01021") is True  # ICICIBANK
    assert validate_isin("INE062A01020") is True  # SBIN
    assert validate_isin("INE1TAE01010") is True  # TMCV
    assert validate_isin("INE002A01019") is False  # bad check digit
    assert validate_isin("US0378331005") is False  # non-Indian
    assert validate_isin("") is False
    assert validate_isin(None) is False


def test_instrument_classification_exclusions():
    assert (
        classify_instrument(
            symbol="RELIANCE", name="Reliance Industries Limited", series="EQ", isin="INE002A01018"
        )[0]
        == "ordinary_equity"
    )
    assert (
        classify_instrument(
            symbol="NIFTYBEES",
            name="Nippon India ETF Nifty 50 BeES",
            series="EQ",
            isin="INF204KB14I2",
        )[0]
        == "etf"
    )
    assert (
        classify_instrument(
            symbol="WCART-RE", name="Womancart Ltd-RE", series="ST", isin="INE0Q9620016"
        )[0]
        == "rights_entitlement"
    )
    assert (
        classify_instrument(
            symbol="EMBASSY", name="Embassy Office Parks REIT", series="RR", isin="INE041025011"
        )[0]
        == "reit"
    )
    assert (
        classify_instrument(
            symbol="INDIGRID", name="IndiGrid InvIT", series="IV", isin="INE219X23014"
        )[0]
        == "invit"
    )
    assert (
        classify_instrument(
            symbol="SGBMAR30", name="Sovereign Gold Bond", series="GB", isin="IN0020220011"
        )[0]
        == "sgb"
    )
    assert (
        classify_instrument(
            symbol="ABCDEBT", name="ABC Limited 9% NCD", series="N1", isin="INE999A07011"
        )[0]
        == "debt"
    )
    assert (
        classify_instrument(
            symbol="ABCPREF", name="ABC Preference Shares", series="P1", isin="INE999A04011"
        )[0]
        == "preference"
    )
    assert (
        classify_instrument(symbol="ABCWAR", name="ABC Warrants", series="W1", isin="INE999A13011")[
            0
        ]
        == "warrant"
    )
    assert (
        classify_instrument(
            symbol="ABCPP", name="ABC Partly Paid", series="E1", isin="IN9999A01011"
        )[0]
        == "partly_paid_equity"
    )


def test_parse_and_merge_nse_bse_dual_and_only(tmp_path: Path):
    nse_csv = (
        "SYMBOL,NAME OF COMPANY,SERIES,DATE OF LISTING,PAID UP VALUE,MARKET LOT,ISIN NUMBER,FACE VALUE\n"
        "ICICIBANK,ICICI Bank Limited,EQ,17-SEP-1997,2,1,INE090A01021,2\n"
        "ONLYNSE,Only NSE Limited,EQ,10-JAN-2024,10,1,INE002A01018,10\n"
        "GOLDETF,Sample Gold ETF,EQ,01-JAN-2020,1,1,INF204KB14I2,1\n"
        "NEWCO,New Listing Limited,EQ,15-DEC-2026,10,1,,10\n"
        "ONLYNSE,Only NSE Limited,EQ,10-JAN-2024,10,1,INE002A01018,10\n"
    )
    sme_csv = (
        "SYMBOL,NAME_OF_COMPANY,SERIES,DATE_OF_LISTING,PAID_UP_VALUE,ISIN_NUMBER,FACE_VALUE\n"
        "SMECO,Sample SME Limited,SM,12-Dec-26,10,INE062A01020,10\n"
        "SMERE-RE,Sample SME-RE,ST,17-Dec-26,10,INE0Q9620016,10\n"
    )
    bse_csv = (
        "Scrip Code,Security ID,Scrip Name,ISIN,Group,Security Type Flag,Status,Face Value,Listing Date\n"
        "532174,ICICIBANK,ICICI Bank Ltd,INE090A01021,A,E,Active,2,1997-09-17\n"
        "599999,BSEONLY,BSE Only Co Ltd,INE018A01030,B,E,Active,2,2010-01-01\n"
        "588888,SUSPCO,Suspended Co Ltd,INE154A01025,Z,E,Suspended,1,2005-01-01\n"
        "577777,DELCO,Delisted Co Ltd,INE238A01034,Z,E,Delisted,2,2001-01-01\n"
        "566666,DEBTCO,Sample Bond,INE999A07011,F,D,Active,1000,2020-01-01\n"
    )
    nc_csv = "SYMBOL,OLD NAME OF THE COMPANY,NEW NAME OF THE COMPANY,EFFECTIVE DATE\nICICIBANK,ICICI Old Name Ltd,ICICI Bank Limited,01-JAN-2002\n"
    sc_csv = "NAME OF THE COMPANY,OLD SYMBOL,NEW SYMBOL,EFFECTIVE DATE\nICICI Bank Limited,ICICIO,ICICIBANK,01-JAN-2002\n"

    nse_main, exc_m = parse_nse_equity_csv(nse_csv, is_sme=False)
    nse_sme, exc_s = parse_nse_equity_csv(sme_csv, is_sme=True)
    bse_rows, exc_b = parse_bse_master_csv(bse_csv)
    assert exc_m == 1  # ETF excluded
    assert exc_s == 1  # -RE excluded
    assert exc_b == 1  # Debt excluded

    snap = merge_security_records(
        nse_main=nse_main,
        nse_sme=nse_sme,
        bse_rows=bse_rows,
        name_changes=parse_nse_name_changes_csv(nc_csv),
        symbol_changes=parse_nse_symbol_changes_csv(sc_csv),
        excluded_non_equity_count=exc_m + exc_s + exc_b,
        generated_at="2026-12-21T00:00:00+00:00",
    )
    assert snap.metadata.duplicate_records_merged == 1

    out = tmp_path / "security_master.json"
    sync_snapshot_atomic(snap, out)
    store = SecurityMasterStore(path=out)

    # Dual-listed merged by ISIN
    icici = store.get_by_symbol("ICICIBANK")
    assert icici is not None
    assert icici.exchange == "NSE/BSE"
    assert icici.bse_scrip_code == "532174"
    assert "ICICIO" in icici.previous_symbols
    assert "ICICI Old Name Ltd" in icici.previous_names
    assert store.resolve_to_yahoo("ICICIBANK", exchange="NSE")[1] == "ICICIBANK.NS"
    assert store.resolve_to_yahoo("ICICIBANK", exchange="BSE")[1] == "ICICIBANK.BO"

    # Lookup by previous symbol
    assert store.get_by_symbol("ICICIO") is not None

    # BSE-only
    bse_only = store.get_by_symbol("BSEONLY", exchange="BSE")
    assert bse_only is not None
    assert bse_only.exchange == "BSE"
    assert store.resolve_to_yahoo("BSEONLY")[1] == "BSEONLY.BO"

    # NSE-only
    nse_only = store.get_by_symbol("ONLYNSE")
    assert nse_only is not None and nse_only.exchange == "NSE"

    # Missing ISIN retained safely
    newco = store.get_by_symbol("NEWCO")
    assert newco is not None and newco.isin is None

    # SME classified separately
    sme = store.get_by_symbol("SMECO")
    assert sme is not None and sme.is_sme is True and sme.market_segment == "SME"

    # Suspended and delisted statuses preserved
    assert store.get_by_symbol("SUSPCO").listing_status == "suspended"
    assert store.get_by_symbol("DELCO").listing_status == "delisted"
    assert store.get_by_symbol("DELCO").is_active is False

    # Stats + pagination + search by ISIN
    stats = store.get_stats()
    assert stats.dual_listed_count == 1
    assert stats.bse_only_count == 1
    assert stats.sme_count == 1
    assert stats.excluded_non_equity_count == 3
    p1 = store.list_securities(include_sme=True, listing_status="all", limit=3)
    assert len(p1.items) == 3 and p1.next_cursor == "3"
    p2 = store.list_securities(
        include_sme=True, listing_status="all", limit=3, cursor=p1.next_cursor
    )
    assert len(p2.items) >= 1
    isin_hits, _ = store.search("INE090A01021")
    assert isin_hits[0].nse_symbol == "ICICIBANK"


def test_invalid_empty_csv_and_atomic_preservation(tmp_path: Path):
    with pytest.raises(ValueError, match="empty"):
        parse_nse_equity_csv("")
    with pytest.raises(ValueError, match="columns"):
        parse_nse_equity_csv("FOO,BAR\n1,2\n")
    with pytest.raises(ValueError, match="empty"):
        parse_bse_master_csv("   ")

    target = tmp_path / "sm.json"
    target.write_text('{"keep":"existing"}', encoding="utf-8")
    empty_snap = merge_security_records(nse_main=[], nse_sme=[], bse_rows=[])
    with pytest.raises(ValueError, match="empty snapshot"):
        sync_snapshot_atomic(empty_snap, target)
    assert json.loads(target.read_text(encoding="utf-8")) == {"keep": "existing"}


def test_stale_snapshot_detection(tmp_path: Path):
    old_ts = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    nse_csv = (
        "SYMBOL,NAME OF COMPANY,SERIES,DATE OF LISTING,PAID UP VALUE,MARKET LOT,ISIN NUMBER,FACE VALUE\n"
        "RELIANCE,Reliance Industries Limited,EQ,29-NOV-1995,10,1,INE002A01018,10\n"
    )
    rows, _ = parse_nse_equity_csv(nse_csv)
    snap = merge_security_records(nse_main=rows, nse_sme=[], bse_rows=[], generated_at=old_ts)
    out = tmp_path / "stale.json"
    sync_snapshot_atomic(snap, out)
    stats = SecurityMasterStore(path=out).get_stats()
    assert stats.is_stale is True
    assert stats.age_days >= 29


def test_securities_api_endpoints_live_snapshot():
    client = TestClient(app)

    r_stats = client.get("/api/securities/stats")
    assert r_stats.status_code == 200
    stats = r_stats.json()
    assert stats["active_ordinary_equities"] > 2000
    assert stats["mainboard_count"] > 2000
    assert stats["sme_count"] > 100
    assert stats["missing_isin_count"] == 0
    assert stats["facts_indexed_issuers"] >= 5

    r_list = client.get("/api/securities?exchange=NSE&segment=MAINBOARD&limit=10")
    assert r_list.status_code == 200
    body = r_list.json()
    assert len(body["items"]) == 10
    assert body["next_cursor"] == "10"

    # Search tests across target Indian equities
    for q, expected in [
        ("ICICI Bank", "ICICIBANK"),
        ("State Bank of India", "SBIN"),
        ("Bharti Airtel", "BHARTIARTL"),
        ("Larsen & Toubro", "LT"),
        ("INE002A01018", "RELIANCE"),
    ]:
        rs = client.get(f"/api/securities/search?q={q}")
        assert rs.status_code == 200
        syms = [h["nse_symbol"] for h in rs.json()["results"]]
        assert expected in syms

    # By symbol & by ID
    r_sym = client.get("/api/securities/by-symbol/BHARTIARTL")
    assert r_sym.status_code == 200
    sec_id = r_sym.json()["security_id"]
    assert r_sym.json()["research_coverage"]["in_research_corpus"] is False
    r_id = client.get(f"/api/securities/{sec_id}")
    assert r_id.status_code == 200
    assert r_id.json()["nse_symbol"] == "BHARTIARTL"

    # Unknown symbol returns 404
    assert client.get("/api/securities/by-symbol/DEFINITELYNOTASTOCK999").status_code == 404
