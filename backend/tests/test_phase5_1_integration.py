"""Phase 5.1 cross-module end-to-end integration, reproducibility, export & governance tests (27 tests).

Synthetic test records (isolated tmp_path SQLite stores) are explicitly separated from real bundled
Phase 1–4.1 evaluation snapshots. Zero network calls, zero LLM calls, ₹0 recurring cost.
"""

import csv
import io
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest
from app.financial.api import get_fact_store
from app.financial.claims import verify_claim
from app.financial.normalizer import check_comparability
from app.financial.schemas import ClaimVerifyRequest, FinancialFact
from app.financial.store import DEFAULT_SNAPSHOT_PATH, FinancialFactStore
from app.forecast_integrity.store import ForecastAuditStore
from app.main import app
from app.platform.report_engine import (
    _safe_csv_cell,
    assemble_research_report,
    build_dashboard_summary,
    get_runtime_capabilities,
    render_report_csv,
    render_report_html,
)
from app.platform.schemas import UnifiedReportRequest
from app.platform.store import ResearchReportStore
from app.research.api import research_index
from app.risk_intelligence.store import RiskAuditStore
from fastapi.testclient import TestClient


def _client() -> TestClient:
    return TestClient(app)


def _fresh_fact_store(tmp_path: Path) -> FinancialFactStore:
    s = FinancialFactStore(
        sqlite_path=tmp_path / "facts.sqlite3", snapshot_path=DEFAULT_SNAPSHOT_PATH
    )
    s.load_snapshot()
    return s


# --- 1. Workflow A: RELIANCE End-to-End ---
def test_01_workflow_reliance_end_to_end():
    c = _client()
    r = c.post(
        "/api/platform/reports/generate",
        json={
            "ticker": "RELIANCE",
            "financial_year": "FY2025-26",
            "comparison_year": "FY2024-25",
            "basis": "consolidated",
            "claims_to_verify": ["RELIANCE revenue increased by 9.75% in FY2025-26"],
        },
    )
    assert r.status_code == 200
    rep = r.json()
    assert rep["llm_used"] is False
    assert len(rep["sections"]) == 8
    assert rep["sections"][1]["data"]["facts_extracted"] >= 50
    assert rep["sections"][2]["data"]["key_citations"]
    assert rep["sections"][2]["data"]["claim_verifications"][0]["verdict"] == "SUPPORTED"
    metric_ids = {m["formula_id"] for m in rep["sections"][3]["data"]["computed_metrics"]}
    assert {"revenue_growth", "pat_growth", "debt_to_equity", "free_cash_flow"} <= metric_ids
    assert rep["sections"][4]["status"] == "AVAILABLE"
    assert rep["sections"][5]["status"] == "AVAILABLE"
    assert rep["all_numeric_claims"]


# --- 2. Workflow B: HDFCBANK Banking & SEC Form 20-F ---
def test_02_workflow_hdfcbank_banking_and_sec_20f():
    c = _client()
    r = c.post(
        "/api/platform/reports/generate",
        json={
            "ticker": "HDFCBANK",
            "financial_year": "FY2025-26",
            "comparison_year": "FY2024-25",
            "basis": "consolidated",
            "claims_to_verify": ["HDFCBANK gross NPA was below 1.5% in FY2025-26"],
        },
    )
    assert r.status_code == 200
    rep = r.json()
    assert "sec_form_20f" in rep["sections"][1]["data"]["accounting_origins"]
    assert "US_GAAP" in " ".join(rep["sections"][1]["data"]["accounting_standards"])
    assert rep["sections"][3]["data"]["is_banking_issuer"] is True
    assert "debt_to_equity" in rep["sections"][3]["data"]["industrial_ratios_not_applicable"]
    assert "current_ratio" in rep["sections"][3]["data"]["industrial_ratios_not_applicable"]
    assert "free_cash_flow" in rep["sections"][3]["data"]["industrial_ratios_not_applicable"]
    assert rep["sections"][2]["data"]["claim_verifications"][0]["verdict"] == "SUPPORTED"
    assert any("SEC Form 20-F" in w for w in rep["sections"][6]["data"]["missing_data_notices"])


# --- 3. Workflow C: INFY IFRS + USD & Cross-Standard Refusal ---
def test_03_workflow_infy_ifrs_usd_and_no_inr_merge():
    c = _client()
    r = c.post(
        "/api/platform/reports/generate",
        json={"ticker": "INFY", "financial_year": "FY2025-26", "comparison_year": "FY2024-25"},
    )
    assert r.status_code == 200
    rep = r.json()
    assert any("IFRS" in s for s in rep["sections"][1]["data"]["accounting_standards"])
    currencies = {nc["currency"] for nc in rep["sections"][3]["numeric_claims"] if nc["currency"]}
    assert "USD" in currencies
    assert "INR" not in currencies

    # Direct comparability refusal between INFY (USD/IFRS) and RELIANCE (INR/IndAS)
    fstore = get_fact_store()
    infy_rev = fstore.query(
        ticker="INFY", metric="revenue_from_operations", financial_year="FY2025-26"
    )[0]
    rel_rev = fstore.query(
        ticker="RELIANCE", metric="revenue_from_operations", financial_year="FY2025-26"
    )[0]
    cmp = check_comparability(infy_rev, rel_rev)
    assert cmp.comparable is False


# --- 4. Workflow D: TCS Market Prices vs Missing Filings ---
def test_04_workflow_tcs_honest_missing_evidence():
    c = _client()
    dash = c.get("/api/platform/dashboard/summary").json()
    tcs = next(x for x in dash["companies"] if x["ticker"] == "TCS")
    assert tcs["indicators"]["official_filings"] == "INACCESSIBLE"
    assert tcs["indicators"]["financial_statements"] == "MISSING_DATA"
    assert tcs["indicators"]["historical_prices"] == "AVAILABLE"
    assert tcs["overall_quality_score"] is None

    r = c.post(
        "/api/platform/reports/generate",
        json={"ticker": "TCS", "claims_to_verify": ["TCS revenue increased by 10% in FY2025-26"]},
    )
    assert r.status_code == 200
    rep = r.json()
    assert rep["sections"][1]["data"]["facts_extracted"] == 0
    assert (
        rep["sections"][2]["data"]["claim_verifications"][0]["verdict"] == "INSUFFICIENT_EVIDENCE"
    )
    assert rep["sections"][3]["data"]["computed_metrics"] == []


# --- 5. Workflow E: Tata Motors Demerger Boundary ---
def test_05_workflow_tata_motors_demerger_isolation():
    c = _client()
    dash = c.get("/api/platform/dashboard/summary").json()
    by_t = {x["ticker"]: x for x in dash["companies"]}
    assert by_t["TATAMOTORS_LEGACY"]["is_active"] is False
    assert by_t["TMPV"]["predecessor_company_id"] == by_t["TATAMOTORS_LEGACY"]["company_id"]
    assert by_t["TMCV"]["predecessor_company_id"] == by_t["TATAMOTORS_LEGACY"]["company_id"]

    fstore = get_fact_store()
    legacy = fstore.query(ticker="TATAMOTORS_LEGACY", include_quarters=True)
    tmpv = fstore.query(ticker="TMPV", include_quarters=True)
    tmcv = fstore.query(ticker="TMCV", include_quarters=True)
    assert {f.company_id for f in legacy} != {f.company_id for f in tmpv}
    if tmpv and tmcv:
        assert {f.company_id for f in tmpv}.isdisjoint({f.company_id for f in tmcv})
        assert check_comparability(tmpv[0], tmcv[0]).comparable is False


# --- 6. Workflow F: Portfolio Risk Linkage (Synthetic Isolated Store) ---
def test_06_workflow_portfolio_risk_linkage(tmp_path: Path):
    rk_store = RiskAuditStore(tmp_path / "risk.sqlite3")
    aid = "RISK-PORT-SYNTH-001"
    rk_store.save(
        aid,
        "portfolio",
        ["RELIANCE", "INFY"],
        "deadbeef1234",
        {
            "portfolio_volatility_annualized": 0.1485,
            "cash_weight": 0.10,
            "hypothetical_scenarios": [{"name": "Tech shock -20%", "portfolio_impact": -0.09}],
        },
    )
    rep = assemble_research_report(
        UnifiedReportRequest(ticker="RELIANCE", risk_analysis_ids=[aid]),
        research_idx=research_index(),
        fact_store=_fresh_fact_store(tmp_path),
        risk_store=rk_store,
    )
    assert rep is not None
    assert rep.context.upstream_snapshot_status[aid] == "retrievable"
    s6_tags = {nc.tag for nc in rep.sections[5].numeric_claims}
    assert {"MODEL_ESTIMATE", "USER_ASSUMPTION", "HYPOTHETICAL_SCENARIO"} <= s6_tags


# --- 7. Canonical Hashing Determinism ---
def test_07_canonical_content_hash_is_deterministic(tmp_path: Path):
    fstore = _fresh_fact_store(tmp_path)
    req = UnifiedReportRequest(
        ticker="RELIANCE", financial_year="FY2025-26", comparison_year="FY2024-25"
    )
    r1 = assemble_research_report(req, research_idx=research_index(), fact_store=fstore)
    r2 = assemble_research_report(req, research_idx=research_index(), fact_store=fstore)
    assert r1 is not None and r2 is not None
    assert r1.research_id != r2.research_id
    assert r1.content_sha256 == r2.content_sha256
    assert len(r1.content_sha256) == 64


# --- 8. Immutable Report Snapshot When Facts Mutate ---
def test_08_old_report_remains_immutable_after_fact_mutation(tmp_path: Path):
    fstore = _fresh_fact_store(tmp_path)
    rstore = ResearchReportStore(tmp_path / "reports.sqlite3")
    req = UnifiedReportRequest(ticker="RELIANCE")
    orig = assemble_research_report(req, research_idx=research_index(), fact_store=fstore)
    assert orig is not None
    rstore.save(orig)
    orig_snapshot_json = orig.model_dump_json()

    # Add a synthetic new fact in the isolated store
    fstore.upsert_facts(
        [
            FinancialFact(
                fact_id="SYNTH-NEW-FACT-1",
                company_id="IND-RELIANCE-INE002A01018",
                legal_issuer="Reliance Industries Limited",
                ticker="RELIANCE",
                document_id="SYNTH-DOC",
                source_document_type="annual_report",
                source_section="Note",
                original_line_item="Synthetic line",
                normalized_metric="other_income",
                statement_type="income_statement",
                raw_value="999",
                normalized_value=Decimal("999"),
                currency="INR",
                unit="crore",
                financial_year="FY2025-26",
                consolidated_or_standalone="consolidated",
                accounting_standard="IndAS",
                extraction_method="synthetic_test",
                extraction_confidence=1.0,
                extracted_at="2026-12-21T00:00:00+00:00",
                instant_or_duration="duration",
            )
        ]
    )
    updated = assemble_research_report(req, research_idx=research_index(), fact_store=fstore)
    assert updated is not None
    assert updated.content_sha256 != orig.content_sha256
    assert (
        updated.context.financial_fact_content_sha256 != orig.context.financial_fact_content_sha256
    )

    reloaded = rstore.get(orig.research_id)
    assert reloaded is not None
    assert reloaded.model_dump_json() == orig_snapshot_json


# --- 9. Append-Only Overwrite Rejected ---
def test_09_report_store_rejects_overwrite(tmp_path: Path):
    fstore = _fresh_fact_store(tmp_path)
    rstore = ResearchReportStore(tmp_path / "reports.sqlite3")
    rep = assemble_research_report(
        UnifiedReportRequest(ticker="RELIANCE"), research_idx=research_index(), fact_store=fstore
    )
    assert rep is not None
    rstore.save(rep)
    with pytest.raises(sqlite3.IntegrityError):
        rstore.save(rep)


# --- 10. Reproducibility Endpoint ---
def test_10_reproducibility_endpoint():
    c = _client()
    rep = c.post("/api/platform/reports/generate", json={"ticker": "RELIANCE"}).json()
    rr = c.get(f"/api/platform/reports/{rep['research_id']}/reproducibility")
    assert rr.status_code == 200
    body = rr.json()
    assert body["content_sha256"] == rep["content_sha256"]
    assert body["formula_versions_count"] >= 10
    assert body["reproducible"] is True


# --- 11. Numeric Claim Tagging Completeness ---
def test_11_numeric_claim_tagging_and_provenance():
    c = _client()
    rep = c.post("/api/platform/reports/generate", json={"ticker": "RELIANCE"}).json()
    valid_tags = {
        "SOURCE_FACT",
        "NORMALIZED_FACT",
        "CALCULATED_METRIC",
        "MODEL_ESTIMATE",
        "USER_ASSUMPTION",
        "HYPOTHETICAL_SCENARIO",
    }
    for nc in rep["all_numeric_claims"]:
        assert nc["tag"] in valid_tags
        assert nc["legal_issuer"] == "Reliance Industries Limited"
        assert nc["unit"]
        if nc["tag"] == "CALCULATED_METRIC":
            assert nc["formula_id"]


# --- 12. Dashboard Summary 7 Separate Indicators ---
def test_12_dashboard_summary_has_seven_distinct_indicators():
    c = _client()
    data = c.get("/api/platform/dashboard/summary").json()
    assert data["company_count"] == 7
    assert data["llm_used"] is False
    for row in data["companies"]:
        assert set(row["indicators"].keys()) == {
            "official_filings",
            "financial_statements",
            "banking_metrics",
            "historical_prices",
            "forecast_validation",
            "risk_analysis",
            "human_reviewed_facts",
        }
        assert row["overall_quality_score"] is None


# --- 13. Untruncated Markdown Export ---
def test_13_markdown_export_untruncated_and_preserves_hashes():
    c = _client()
    rep = c.post("/api/platform/reports/generate", json={"ticker": "RELIANCE"}).json()
    md = c.get(f"/api/platform/reports/{rep['research_id']}/markdown")
    assert md.status_code == 200
    assert rep["content_sha256"] in md.text
    assert rep["report_sha256"] in md.text
    assert "Source Citations" in md.text
    assert "Section 8" in md.text
    assert rep["disclaimer"] in md.text


# --- 14. JSON Export Envelope Metadata ---
def test_14_json_export_preserves_template_and_formula_versions():
    c = _client()
    rep = c.post("/api/platform/reports/generate", json={"ticker": "RELIANCE"}).json()
    got = c.get(f"/api/platform/reports/{rep['research_id']}").json()
    assert got["context"]["report_template_version"] == "unified-dossier-v2"
    assert "revenue_growth" in got["context"]["formula_versions"]
    assert got["llm_used"] is False


# --- 15. CSV Export & Formula-Injection Neutralization ---
def test_15_csv_export_and_formula_neutralization():
    assert _safe_csv_cell("=SUM(1,2)") == "'=SUM(1,2)"
    assert _safe_csv_cell("+1+1") == "'+1+1"
    assert _safe_csv_cell("-12.34", allow_numeric=True) == "-12.34"
    c = _client()
    rep = c.post("/api/platform/reports/generate", json={"ticker": "RELIANCE"}).json()
    resp = c.get(f"/api/platform/reports/{rep['research_id']}/csv")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    rows = list(csv.reader(io.StringIO(resp.text)))
    assert len(rows) > 5
    types = {r[0] for r in rows[1:]}
    assert {"numeric_claim", "citation", "disclaimer"} <= types


# --- 16. Print-Friendly HTML Export & XSS Escaping ---
def test_16_html_export_print_friendly_and_escaped(tmp_path: Path):
    rep = assemble_research_report(
        UnifiedReportRequest(ticker="RELIANCE", claims_to_verify=["<script>alert(1)</script>"]),
        research_idx=research_index(),
        fact_store=_fresh_fact_store(tmp_path),
    )
    assert rep is not None
    html_doc = render_report_html(rep)
    assert "@media print" in html_doc
    assert "<script>alert(1)</script>" not in html_doc
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_doc
    assert rep.content_sha256 in html_doc


# --- 17. Direct CSV Renderer Helper Check ---
def test_17_csv_helper_preserves_disclaimer(tmp_path: Path):
    rep = assemble_research_report(
        UnifiedReportRequest(ticker="TCS"),
        research_idx=research_index(),
        fact_store=_fresh_fact_store(tmp_path),
    )
    assert rep is not None
    out = render_report_csv(rep)
    assert "NON_ADVISORY" in out
    assert rep.content_sha256 in out


# --- 18. Unavailable Forecast Run ID Flagged Honestly ---
def test_18_unavailable_forecast_run_id_flagged(tmp_path: Path):
    fc_store = ForecastAuditStore(tmp_path / "fc.sqlite3")
    rep = assemble_research_report(
        UnifiedReportRequest(ticker="RELIANCE", forecast_run_ids=["FCAST-DOES-NOT-EXIST"]),
        research_idx=research_index(),
        fact_store=_fresh_fact_store(tmp_path),
        forecast_store=fc_store,
    )
    assert rep is not None
    assert rep.reproducibility_status == "UNAVAILABLE"
    assert rep.context.upstream_snapshot_status["FCAST-DOES-NOT-EXIST"] == "unavailable"
    assert rep.sections[4].status == "PARTIALLY_AVAILABLE"


# --- 19. Unavailable Risk Analysis ID Flagged Honestly ---
def test_19_unavailable_risk_analysis_id_flagged(tmp_path: Path):
    rk_store = RiskAuditStore(tmp_path / "rk.sqlite3")
    rep = assemble_research_report(
        UnifiedReportRequest(ticker="RELIANCE", risk_analysis_ids=["RISK-MISSING-999"]),
        research_idx=research_index(),
        fact_store=_fresh_fact_store(tmp_path),
        risk_store=rk_store,
    )
    assert rep is not None
    assert rep.reproducibility_status == "UNAVAILABLE"
    assert rep.context.upstream_snapshot_status["RISK-MISSING-999"] == "unavailable"
    assert rep.sections[5].status == "PARTIALLY_AVAILABLE"


# --- 20. Invalid Company IDs Return 404 ---
def test_20_invalid_company_returns_404():
    c = _client()
    assert c.get("/api/platform/companies/NOT_A_REAL_ISSUER/overview").status_code == 404
    assert (
        c.post("/api/platform/reports/generate", json={"ticker": "NOT_A_REAL_ISSUER"}).status_code
        == 404
    )
    assert c.get("/api/platform/reports/RPT-NONEXISTENT").status_code == 404
    assert c.get("/api/platform/reports/RPT-NONEXISTENT/csv").status_code == 404
    assert c.get("/api/platform/reports/RPT-NONEXISTENT/html").status_code == 404


# --- 21. Inconsistent Reporting Period Handled Safely ---
def test_21_inconsistent_reporting_period_returns_insufficient():
    c = _client()
    rep = c.post(
        "/api/platform/reports/generate",
        json={
            "ticker": "RELIANCE",
            "financial_year": "FY2010-11",
            "comparison_year": "FY2009-10",
            "claims_to_verify": ["RELIANCE revenue increased by 15% in FY2010-11"],
        },
    ).json()
    assert rep["sections"][3]["data"]["computed_metrics"] == []
    assert (
        rep["sections"][2]["data"]["claim_verifications"][0]["verdict"] == "INSUFFICIENT_EVIDENCE"
    )


# --- 22. Unsupported Claim Never Fabricated ---
def test_22_unsupported_claim_returns_invalid_or_insufficient(tmp_path: Path):
    fstore = _fresh_fact_store(tmp_path)
    res = verify_claim(ClaimVerifyRequest(claim="Share price will double next quarter"), fstore)
    assert res.verdict == "INVALID_CLAIM"


# --- 23. Human-Review Authorization Modes (local dev / disabled / token_protected) ---
def test_23_human_review_auth_guard_and_dev_notice(monkeypatch, tmp_path: Path):
    from app.core.config import settings

    iso_store = _fresh_fact_store(tmp_path)
    sample_fact = iso_store.query(ticker="RELIANCE", include_quarters=True)[0]
    orig_raw = sample_fact.raw_value
    app.dependency_overrides[get_fact_store] = lambda: iso_store
    try:
        c = _client()
        review_body = {
            "action": "confirm",
            "reviewer_id": "qa-tester",
            "reason": "Regression auth mode check",
        }

        # Mode 1: Local development without key -> development_unauthenticated, write_enabled=True
        monkeypatch.delenv("VERCEL", raising=False)
        monkeypatch.delenv("FINQUANT_REVIEW_API_KEY", raising=False)
        monkeypatch.setattr(settings, "vercel", False)

        q_dev = c.get("/api/financial/review/queue?ticker=RELIANCE&limit=1").json()
        assert q_dev["auth_mode"] == "development_unauthenticated"
        assert q_dev["write_enabled"] is True
        assert "development" in q_dev["auth_notice"].lower()
        assert c.get("/api/platform/runtime-capabilities").json()["review_auth_mode"] == (
            "development_unauthenticated"
        )
        assert c.get("/api/platform/status").json()["review_auth_mode"] == (
            "development_unauthenticated"
        )
        r_dev = c.post(f"/api/financial/facts/{sample_fact.fact_id}/review", json=review_body)
        assert r_dev.status_code == 200
        assert r_dev.headers.get("X-FinQuant-Review-Mode") == "development-unauthenticated"
        assert iso_store.get_fact(sample_fact.fact_id).raw_value == orig_raw

        # Mode 2: Vercel without key (including whitespace-only key) -> disabled, write_enabled=False, 503
        monkeypatch.setenv("VERCEL", "1")
        monkeypatch.setenv("FINQUANT_REVIEW_API_KEY", "   ")
        q_dis = c.get("/api/financial/review/queue?ticker=RELIANCE&limit=1")
        assert q_dis.status_code == 200
        q_dis_body = q_dis.json()
        assert q_dis_body["auth_mode"] == "disabled"
        assert q_dis_body["write_enabled"] is False
        assert "disabled" in q_dis_body["auth_notice"].lower()
        assert "read-only" in q_dis_body["auth_notice"].lower()
        assert c.get("/api/platform/runtime-capabilities").json()["review_auth_mode"] == "disabled"
        assert c.get("/api/platform/status").json()["review_auth_mode"] == "disabled"

        reviews_before = len(iso_store.list_reviews(sample_fact.fact_id))
        r_dis = c.post(f"/api/financial/facts/{sample_fact.fact_id}/review", json=review_body)
        assert r_dis.status_code == 503
        assert r_dis.headers.get("X-FinQuant-Review-Mode") == "disabled"
        assert len(iso_store.list_reviews(sample_fact.fact_id)) == reviews_before

        # Mode 3: Any env with FINQUANT_REVIEW_API_KEY -> token_protected, write_enabled=False (browser read-only)
        for is_vercel in (False, True):
            if is_vercel:
                monkeypatch.setenv("VERCEL", "1")
            else:
                monkeypatch.delenv("VERCEL", raising=False)
            monkeypatch.setenv("FINQUANT_REVIEW_API_KEY", "test-secret-review-token")

            q_tok = c.get("/api/financial/review/queue?ticker=RELIANCE&limit=1").json()
            assert q_tok["auth_mode"] == "token_protected"
            assert q_tok["write_enabled"] is False
            assert "read-only" in q_tok["auth_notice"].lower()
            assert (
                c.get("/api/platform/runtime-capabilities").json()["review_auth_mode"]
                == "token_protected"
            )
            assert c.get("/api/platform/status").json()["review_auth_mode"] == "token_protected"

            r_missing = c.post(
                f"/api/financial/facts/{sample_fact.fact_id}/review", json=review_body
            )
            assert r_missing.status_code == 401
            assert r_missing.headers.get("X-FinQuant-Review-Mode") == "token-protected"

            r_wrong = c.post(
                f"/api/financial/facts/{sample_fact.fact_id}/review",
                headers={"X-Review-Key": "wrong-token"},
                json=review_body,
            )
            assert r_wrong.status_code == 401

            r_ok = c.post(
                f"/api/financial/facts/{sample_fact.fact_id}/review",
                headers={"X-Review-Key": "test-secret-review-token"},
                json=review_body,
            )
            assert r_ok.status_code == 200
            assert r_ok.headers.get("X-FinQuant-Review-Mode") == "token-protected"
            assert iso_store.get_fact(sample_fact.fact_id).raw_value == orig_raw
    finally:
        app.dependency_overrides.pop(get_fact_store, None)


# --- 24. No Secrets Leaked in Platform Status / Runtime Caps ---
def test_24_no_secrets_in_platform_endpoints():
    c = _client()
    for ep in ["/api/platform/status", "/api/platform/runtime-capabilities"]:
        txt = c.get(ep).text
        assert "GEMINI_API_KEY" not in txt
        assert "SILICONFLOW_API_KEY" not in txt
        assert "pk-" not in txt


# --- 25. Local vs Serverless Capability Audit ---
def test_25_runtime_capabilities_reports_serverless_limits(monkeypatch):
    caps_local = get_runtime_capabilities()
    assert "packages_available" in caps_local
    assert "artifacts_present" in caps_local
    assert caps_local["serverless_limitations"]

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("FINQUANT_REVIEW_API_KEY", raising=False)
    caps_v = get_runtime_capabilities()
    assert caps_v["runtime_environment"] == "vercel_serverless"
    assert caps_v["review_auth_mode"] == "disabled"


# --- 26. Partial Subsystem Isolation ---
def test_26_empty_upstream_stores_do_not_crash_dashboard_summary(tmp_path: Path):
    summary = build_dashboard_summary(
        research_idx=research_index(),
        fact_store=_fresh_fact_store(tmp_path),
        forecast_store=ForecastAuditStore(tmp_path / "empty_fc.sqlite3"),
        risk_store=RiskAuditStore(tmp_path / "empty_rk.sqlite3"),
    )
    assert summary.company_count == 7


# --- 27. BUY/HOLD/SELL & Full Phase 1–5.1 Endpoint Regressions ---
def test_27_full_api_regressions():
    c = _client()
    for ep in [
        "/api/health",
        "/api/methodology",
        "/api/models",
        "/api/rag/status",
        "/api/research/status",
        "/api/financial/coverage/RELIANCE",
        "/api/forecast/status",
        "/api/risk/status",
        "/api/platform/status",
        "/api/platform/runtime-capabilities",
        "/api/platform/dashboard/summary",
        "/openapi.json",
    ]:
        assert c.get(ep).status_code == 200, f"Regression failure on {ep}"
