"""Comprehensive unit & integration tests for Phase 2 Financial Intelligence & Claim Verification."""

from decimal import Decimal
from pathlib import Path

from app.financial.claims import verify_claim
from app.financial.formulas import (
    compute_free_cash_flow,
    compute_growth_rate,
    compute_ratio,
    synthesize_total_borrowings,
)
from app.financial.normalizer import (
    check_comparability,
    convert_unit,
    parse_decimal_value,
    to_base_currency,
)
from app.financial.schemas import ClaimVerifyRequest, FinancialFact
from app.financial.store import DEFAULT_SNAPSHOT_PATH, FinancialFactStore
from app.main import app
from fastapi.testclient import TestClient


def _make_fact(**overrides) -> FinancialFact:
    base = {
        "fact_id": "FACT-TEST-1",
        "company_id": "IND-RELIANCE-INE002A01018",
        "legal_issuer": "Reliance Industries Limited",
        "ticker": "RELIANCE",
        "document_id": "TEST-DOC",
        "source_document_type": "annual_report",
        "source_document_url": "https://example.com/filing.pdf",
        "source_checksum": "abc123",
        "source_page": 100,
        "source_section": "Financial Statements",
        "source_chunk_id": "TEST-CHUNK-1",
        "original_line_item": "Revenue from Operations",
        "normalized_metric": "revenue_from_operations",
        "statement_type": "income_statement",
        "raw_value": "100",
        "normalized_value": Decimal("100"),
        "currency": "INR",
        "unit": "crore",
        "scale": Decimal("10000000"),
        "sign": 1,
        "instant_or_duration": "duration",
        "financial_year": "FY2025-26",
        "fiscal_quarter": None,
        "consolidated_or_standalone": "consolidated",
        "accounting_standard": "IndAS",
        "source_format": "pdf",
        "extraction_method": "unit-test",
        "audit_status": "audited",
        "restatement_status": "original",
        "extraction_confidence": 1.0,
        "validation_status": "valid",
        "extracted_at": "2026-12-21T00:00:00+00:00",
    }
    base.update(overrides)
    return FinancialFact(**base)


def test_decimal_parsing_indian_international_and_negatives():
    assert parse_decimal_value("10,75,675") == (Decimal("1075675"), 1)
    assert parse_decimal_value("(1,22,916)") == (Decimal("-122916"), -1)
    assert parse_decimal_value("₹ 4,39,695") == (Decimal("439695"), 1)
    assert parse_decimal_value("US$ 27,153.7") == (Decimal("27153.7"), 1)
    assert parse_decimal_value("19.71%") == (Decimal("19.71"), 1)
    assert parse_decimal_value("-") == (None, 1)
    assert parse_decimal_value("—") == (None, 1)


def test_unit_and_scale_normalization_exact_decimal():
    assert to_base_currency(Decimal("1"), "crore") == Decimal("10000000")
    assert to_base_currency(Decimal("1"), "lakh") == Decimal("100000")
    assert to_base_currency(Decimal("1"), "million") == Decimal("1000000")
    assert to_base_currency(Decimal("1"), "thousand") == Decimal("1000")
    assert to_base_currency(Decimal("1"), "billion") == Decimal("1000000000")
    # 1 crore == 10 million == 100 lakhs
    assert convert_unit(Decimal("1"), "crore", "million") == Decimal("10")
    assert convert_unit(Decimal("1"), "crore", "lakh") == Decimal("100")


def test_comparability_guards_basis_currency_period_and_corporate_action():
    base = _make_fact()
    # Different reporting basis
    sa = _make_fact(fact_id="F2", consolidated_or_standalone="standalone")
    assert not check_comparability(base, sa).comparable

    # Different currency
    usd = _make_fact(fact_id="F3", currency="USD")
    assert not check_comparability(base, usd).comparable

    # Annual vs quarterly granularity
    q2 = _make_fact(fact_id="F4", fiscal_quarter="Q2")
    assert not check_comparability(base, q2).comparable

    # Instant vs duration
    inst = _make_fact(fact_id="F5", instant_or_duration="instant")
    assert not check_comparability(base, inst).comparable

    # Pre-demerger TATAMOTORS_LEGACY vs post-demerger TMPV
    leg = _make_fact(
        fact_id="F6",
        company_id="IND-TATAMOTORS-LEGACY-INE155A01022",
        ticker="TATAMOTORS_LEGACY",
        financial_year="FY2024-25",
    )
    tmpv = _make_fact(
        fact_id="F7",
        company_id="IND-TMPV-INE155A01022",
        ticker="TMPV",
        financial_year="FY2025-26",
    )
    cmp_strict = check_comparability(tmpv, leg, allow_corporate_action_lineage=False)
    assert not cmp_strict.comparable
    cmp_lineage = check_comparability(tmpv, leg, allow_corporate_action_lineage=True)
    assert cmp_lineage.comparable
    assert cmp_lineage.corporate_action_warning is not None

    # Cross-company (RELIANCE vs INFY)
    infy = _make_fact(fact_id="F8", company_id="IND-INFY-INE009A01021", ticker="INFY")
    assert not check_comparability(base, infy).comparable


def test_deterministic_formulas_and_zero_negative_denominators():
    rev_26 = _make_fact(
        fact_id="R26", normalized_value=Decimal("1075675"), financial_year="FY2025-26"
    )
    rev_25 = _make_fact(
        fact_id="R25", normalized_value=Decimal("980136"), financial_year="FY2024-25"
    )
    g = compute_growth_rate("revenue_growth", rev_26, rev_25)
    # Independently verified: (1075675 / 980136 - 1) * 100 = 9.74752483... -> 9.75%
    assert g.value == Decimal("9.75")
    assert g.validation_status == "valid"
    assert g.input_fact_ids == ["R26", "R25"]

    # Scale-mixed exact growth: 100 million vs 8 crore (80 million) -> +25.00%
    m_cur = _make_fact(
        fact_id="MC", normalized_value=Decimal("100"), unit="million", scale=Decimal("1000000")
    )
    m_prev = _make_fact(
        fact_id="MP",
        normalized_value=Decimal("8"),
        unit="crore",
        scale=Decimal("10000000"),
        financial_year="FY2024-25",
    )
    gs = compute_growth_rate("revenue_growth", m_cur, m_prev)
    assert gs.value == Decimal("25.00")

    # Zero denominator guard
    zero_prev = _make_fact(fact_id="Z0", normalized_value=Decimal("0"), financial_year="FY2024-25")
    gz = compute_growth_rate("revenue_growth", rev_26, zero_prev)
    assert gz.value is None
    assert gz.validation_status == "invalid"

    # Negative denominator guard
    neg_prev = _make_fact(fact_id="N0", normalized_value=Decimal("-50"), financial_year="FY2024-25")
    gn = compute_growth_rate("pat_growth", rev_26, neg_prev)
    assert gn.value is None
    assert gn.validation_status == "warning"

    # Free Cash Flow: 192113 - |-122916| = 69197
    cfo = _make_fact(
        fact_id="CFO", normalized_metric="operating_cash_flow", normalized_value=Decimal("192113")
    )
    capex = _make_fact(
        fact_id="CAPEX",
        normalized_metric="capital_expenditure",
        normalized_value=Decimal("-122916"),
    )
    fcf = compute_free_cash_flow(cfo, capex)
    assert fcf.value == Decimal("69197.00")

    # Total borrowings synthesis: 270751 + 103670 = 374421
    lt = _make_fact(
        fact_id="LT",
        normalized_metric="long_term_borrowings",
        normalized_value=Decimal("270751"),
        instant_or_duration="instant",
    )
    st = _make_fact(
        fact_id="ST",
        normalized_metric="short_term_borrowings",
        normalized_value=Decimal("103670"),
        instant_or_duration="instant",
    )
    tot = synthesize_total_borrowings(lt, st)
    assert tot is not None
    assert tot.normalized_value == Decimal("374421.00")

    # Zero denominator on ratio
    eq0 = _make_fact(
        fact_id="EQ0",
        normalized_metric="total_equity",
        normalized_value=Decimal("0"),
        instant_or_duration="instant",
    )
    de0 = compute_ratio("debt_to_equity", tot, eq0)
    assert de0.value is None
    assert de0.validation_status == "invalid"


def test_sqlite_store_dedup_and_restatement_versioning(tmp_path: Path):
    db_path = tmp_path / "facts.sqlite3"
    store = FinancialFactStore(sqlite_path=db_path, snapshot_path=tmp_path / "snap.json")
    f1 = _make_fact(fact_id="F-V1", raw_value="100", normalized_value=Decimal("100"))
    c1 = store.upsert_facts([f1])
    assert c1 == {"inserted": 1, "skipped_duplicate": 0, "versioned_restatement": 0}

    # Exact duplicate skipped
    c2 = store.upsert_facts([f1])
    assert c2 == {"inserted": 0, "skipped_duplicate": 1, "versioned_restatement": 0}

    # Restated value increments version & logs audit history
    f2 = _make_fact(
        fact_id="F-V2", raw_value="105", normalized_value=Decimal("105"), source_checksum="xyz789"
    )
    c3 = store.upsert_facts([f2])
    assert c3 == {"inserted": 0, "skipped_duplicate": 0, "versioned_restatement": 1}
    active = store.query(ticker="RELIANCE")
    assert len(active) == 1
    assert active[0].version == 2
    assert active[0].restatement_status == "restated"
    assert len(store.audit_history()) == 2


def test_real_snapshot_claims_and_infy_usd_fix():
    store = FinancialFactStore(sqlite_path=None, snapshot_path=DEFAULT_SNAPSHOT_PATH)
    facts = store.load_snapshot()
    assert len(facts) >= 150

    # Verify INFY currency bug fixed (USD, NOT INR)
    infy_rev = store.query(
        ticker="INFY", metric="revenue_from_operations", financial_year="FY2025-26"
    )
    assert len(infy_rev) == 1
    assert infy_rev[0].currency == "USD"
    assert infy_rev[0].normalized_value == Decimal("20158")

    # Verify HDFCBANK banking ratio footnote bug fixed (FY26 CAR = 19.71%, NIM = 3.6%)
    car_26 = store.query(
        ticker="HDFCBANK", metric="capital_adequacy_ratio", financial_year="FY2025-26"
    )
    nim_26 = store.query(
        ticker="HDFCBANK", metric="net_interest_margin", financial_year="FY2025-26"
    )
    assert car_26[0].normalized_value == Decimal("19.71")
    assert nim_26[0].normalized_value == Decimal("3.6")

    # Claim checks
    res_over = verify_claim(
        ClaimVerifyRequest(claim="RELIANCE revenue increased by 30% in FY2025-26"), store
    )
    assert res_over.verdict == "PARTIALLY_SUPPORTED"
    assert res_over.calculated_value == "9.75"
    assert not res_over.llm_used

    res_tcs = verify_claim(
        ClaimVerifyRequest(claim="TCS revenue increased by 10% in FY2025-26"), store
    )
    assert res_tcs.verdict == "INSUFFICIENT_EVIDENCE"

    res_inv = verify_claim(ClaimVerifyRequest(claim="Stock price will double soon"), store)
    assert res_inv.verdict == "INVALID_CLAIM"


def test_phase2_api_endpoints_and_phase1_regression():
    client = TestClient(app)

    # All 7 Phase 2 endpoints
    r_facts = client.get("/api/financial/facts/RELIANCE")
    assert r_facts.status_code == 200
    assert r_facts.json()["total"] >= 50

    r_stmt = client.get("/api/financial/statements/HDFCBANK?statement_type=banking")
    assert r_stmt.status_code == 200
    assert r_stmt.json()["is_banking_issuer"] is True
    assert len(r_stmt.json()["rows"]) >= 6

    r_met = client.get(
        "/api/financial/metrics/RELIANCE?financial_year=FY2025-26&comparison_year=FY2024-25"
    )
    assert r_met.status_code == 200
    assert r_met.json()["llm_used"] is False
    metric_ids = {m["formula_id"] for m in r_met.json()["metrics"]}
    assert {
        "revenue_growth",
        "pat_growth",
        "net_profit_margin",
        "debt_to_equity",
        "current_ratio",
        "free_cash_flow",
    } <= metric_ids

    r_cmp = client.post(
        "/api/financial/compare",
        json={
            "ticker": "RELIANCE",
            "metric": "revenue_from_operations",
            "current_period": "FY2025-26",
            "previous_period": "FY2024-25",
            "basis": "consolidated",
        },
    )
    assert r_cmp.status_code == 200
    assert r_cmp.json()["comparability"]["comparable"] is True
    assert r_cmp.json()["percent_change"] == "9.75"

    r_calc = client.post(
        "/api/financial/calculate",
        json={
            "ticker": "RELIANCE",
            "formula_id": "free_cash_flow",
            "financial_year": "FY2025-26",
            "basis": "consolidated",
        },
    )
    assert r_calc.status_code == 200
    assert r_calc.json()["value"] == "69197"

    r_clm = client.post(
        "/api/claims/verify",
        json={"claim": "HDFCBANK gross NPA was below 1.5% in FY2025-26"},
    )
    assert r_clm.status_code == 200
    assert r_clm.json()["verdict"] == "SUPPORTED"

    r_cov_tcs = client.get("/api/financial/coverage/TCS")
    assert r_cov_tcs.status_code == 200
    assert r_cov_tcs.json()["coverage_level"] == "none"

    # Regression checks on existing endpoints
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/rag/status").status_code == 200
    assert client.get("/api/research/status").status_code == 200


def test_phase2_1_human_review_immutability_banking_safety_and_cross_standard(tmp_path: Path):
    from app.financial.schemas import FactReviewRequest

    # 1. Strict cross-standard comparability refusal (IndAS vs US GAAP vs IFRS)
    indas = _make_fact(fact_id="STD-1", accounting_standard="IndAS")
    us_gaap = _make_fact(fact_id="STD-2", accounting_standard="SEC_20F_US_GAAP")
    ifrs = _make_fact(fact_id="STD-3", accounting_standard="IFRS")
    assert not check_comparability(indas, us_gaap).comparable
    assert not check_comparability(indas, ifrs).comparable
    assert not check_comparability(us_gaap, ifrs).comparable
    assert check_comparability(indas, us_gaap, allow_cross_standard_conversion=True).comparable

    # 2. Immutable human fact review workflow — original raw_value NEVER overwritten
    db_path = tmp_path / "review.sqlite3"
    store = FinancialFactStore(sqlite_path=db_path, snapshot_path=tmp_path / "snap.json")
    f = _make_fact(fact_id="REV-F1", raw_value="10,75,675", normalized_value=Decimal("1075675"))
    store.upsert_facts([f])

    rec_confirm = store.record_human_review(
        "REV-F1",
        FactReviewRequest(
            action="confirm",
            reviewer_id="qa-reviewer",
            reason="Verified against AR p.101",
            source_page_checked=101,
        ),
    )
    assert rec_confirm is not None
    assert rec_confirm.resulting_status == "human_confirmed"
    after_confirm = store.get_fact("REV-F1")
    assert after_confirm is not None and after_confirm.human_verified is True

    # Correct value — original raw_value MUST remain "10,75,675"
    rec_corr = store.record_human_review(
        "REV-F1",
        FactReviewRequest(
            action="correct_value",
            reviewer_id="qa-reviewer",
            reason="Typo check test",
            corrected_raw_value="10,75,676",
        ),
    )
    assert rec_corr is not None
    after_corr = store.get_fact("REV-F1")
    assert after_corr is not None
    assert after_corr.raw_value == "10,75,675"
    assert after_corr.human_corrected_value == "10,75,676"
    assert len(store.list_reviews("REV-F1")) == 2

    # Flag ambiguous unit & incorrect period
    store.record_human_review(
        "REV-F1",
        FactReviewRequest(
            action="flag_ambiguous_unit",
            reviewer_id="qa-reviewer",
            reason="Check lakh vs crore header",
        ),
    )
    after_flag = store.get_fact("REV-F1")
    assert after_flag is not None
    assert after_flag.review_status == "flagged_ambiguous_unit"
    assert after_flag.human_verified is False

    # 3. Banking vs industrial NOT_APPLICABLE formula guards + Coverage quality score withholding
    client = TestClient(app)
    r_na_bank = client.post(
        "/api/financial/calculate",
        json={"ticker": "HDFCBANK", "formula_id": "debt_to_equity", "financial_year": "FY2025-26"},
    )
    assert r_na_bank.status_code == 200
    assert r_na_bank.json()["status"] == "NOT_APPLICABLE"

    r_na_ind = client.post(
        "/api/financial/calculate",
        json={
            "ticker": "RELIANCE",
            "formula_id": "credit_to_deposit_ratio",
            "financial_year": "FY2025-26",
        },
    )
    assert r_na_ind.status_code == 200
    assert r_na_ind.json()["status"] == "NOT_APPLICABLE"

    # HDFCBANK credit-to-deposit ratio works deterministically
    r_cd = client.post(
        "/api/financial/calculate",
        json={
            "ticker": "HDFCBANK",
            "formula_id": "credit_to_deposit_ratio",
            "financial_year": "FY2025-26",
        },
    )
    assert r_cd.status_code == 200
    assert r_cd.json()["value"] == "99.97"

    # Coverage dashboard withholds overall_quality_score when missing metrics or unverified
    r_cov_hdfc = client.get("/api/financial/coverage/HDFCBANK")
    assert r_cov_hdfc.status_code == 200
    cov = r_cov_hdfc.json()
    assert cov["overall_quality_score"] is None
    assert "net_npa" in cov["missing_metrics"]
    assert "casa_ratio" in cov["missing_metrics"]
    assert "debt_to_equity" in cov["not_applicable_formulas"]
    assert "credit_to_deposit_ratio" in cov["supported_formulas"]

    # Review queue endpoint returns exact supporting passage
    r_q = client.get("/api/financial/review/queue?ticker=RELIANCE&limit=5")
    assert r_q.status_code == 200
    assert len(r_q.json()["items"]) == 5
    assert r_q.json()["items"][0]["accounting_origin"] == "domestic_indian_statutory"

    # Phase 2.1 INFY Balance Sheet & Cash Flow checks
    r_infy_met = client.get(
        "/api/financial/metrics/INFY?financial_year=FY2025-26&comparison_year=FY2024-25"
    )
    assert r_infy_met.status_code == 200
    infy_ids = {m["formula_id"]: m["value"] for m in r_infy_met.json()["metrics"]}
    assert infy_ids["free_cash_flow"] == "3733"
    assert infy_ids["current_ratio"] == "1.98"
