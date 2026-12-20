"""End-to-end integration tests for Phase 5 Unified Research & Decision Intelligence Platform."""

from pathlib import Path

from app.main import app
from app.platform.store import ResearchReportStore
from fastapi.testclient import TestClient


def test_platform_status_and_companies_matrix():
    client = TestClient(app)

    r_status = client.get("/api/platform/status")
    assert r_status.status_code == 200
    body = r_status.json()
    assert body["zero_cost_compliant"] is True
    assert body["llm_used"] is False
    assert len(body["modules"]) == 6

    r_cos = client.get("/api/platform/companies")
    assert r_cos.status_code == 200
    data = r_cos.json()
    assert data["count"] == 7
    by_t = {c["context"]["ticker"]: c for c in data["companies"]}

    # Verify corporate-action lineage preserved across unified overview
    assert by_t["TMPV"]["predecessor_company_id"] == "IND-TATAMOTORS-LEGACY-INE155A01022"
    assert by_t["TMCV"]["predecessor_company_id"] == "IND-TATAMOTORS-LEGACY-INE155A01022"
    assert by_t["TATAMOTORS_LEGACY"]["is_active"] is False

    # Verify TCS honestly shows INACCESSIBLE / MISSING_DATA (never fabricated coverage!)
    tcs_caps = {c["module"]: c["state"] for c in by_t["TCS"]["capabilities"]}
    assert tcs_caps["Evidence Intelligence (Phase 1)"] == "INACCESSIBLE"
    assert tcs_caps["Financial Intelligence (Phase 2/2.1)"] == "MISSING_DATA"


def test_unified_8_section_report_generation_persistence_and_markdown(tmp_path: Path):
    client = TestClient(app)

    # 1. RELIANCE full 8-section deterministic report
    r_gen = client.post(
        "/api/platform/reports/generate",
        json={
            "ticker": "RELIANCE",
            "financial_year": "FY2025-26",
            "comparison_year": "FY2024-25",
            "basis": "consolidated",
            "claims_to_verify": ["RELIANCE revenue increased by 9.75% in FY2025-26"],
        },
    )
    assert r_gen.status_code == 200
    rep = r_gen.json()
    assert rep["llm_used"] is False
    assert len(rep["sections"]) == 8
    assert rep["sections"][2]["data"]["claim_verifications"][0]["verdict"] == "SUPPORTED"
    assert len(rep["sections"][3]["data"]["computed_metrics"]) >= 4
    assert rep["sections"][4]["status"] == "AVAILABLE"  # Forecast integrity snapshot
    assert rep["sections"][5]["status"] == "AVAILABLE"  # Risk snapshot
    assert len(rep["report_sha256"]) == 64

    rid = rep["research_id"]
    # Retrieve persisted report + markdown
    r_get = client.get(f"/api/platform/reports/{rid}")
    assert r_get.status_code == 200
    assert r_get.json()["report_sha256"] == rep["report_sha256"]

    r_md = client.get(f"/api/platform/reports/{rid}/markdown")
    assert r_md.status_code == 200
    assert "Reliance Industries Limited" in r_md.text
    assert "Section 8" in r_md.text

    # 2. HDFCBANK report enforces banking-only separation
    r_hdfc = client.post(
        "/api/platform/reports/generate",
        json={
            "ticker": "HDFCBANK",
            "financial_year": "FY2025-26",
            "comparison_year": "FY2024-25",
            "basis": "consolidated",
            "claims_to_verify": ["HDFCBANK gross NPA was below 1.5% in FY2025-26"],
        },
    )
    assert r_hdfc.status_code == 200
    hrep = r_hdfc.json()
    assert hrep["sections"][3]["data"]["is_banking_issuer"] is True
    assert "debt_to_equity" in hrep["sections"][3]["data"]["industrial_ratios_not_applicable"]
    assert hrep["sections"][2]["data"]["claim_verifications"][0]["verdict"] == "SUPPORTED"

    # 3. TCS report honestly reflects PARTIALLY_AVAILABLE / missing filings
    r_tcs = client.post(
        "/api/platform/reports/generate",
        json={"ticker": "TCS", "claims_to_verify": ["TCS revenue increased by 10% in FY2025-26"]},
    )
    assert r_tcs.status_code == 200
    assert (
        r_tcs.json()["sections"][2]["data"]["claim_verifications"][0]["verdict"]
        == "INSUFFICIENT_EVIDENCE"
    )

    # 4. Unknown ticker returns clean 404
    assert client.get("/api/platform/companies/DOESNOTEXIST/overview").status_code == 404

    # 5. Isolated SQLite store sanity
    local_store = ResearchReportStore(tmp_path / "rpt.sqlite3")
    from app.platform.schemas import UnifiedResearchReport

    local_store.save(UnifiedResearchReport.model_validate(rep))
    assert len(local_store.list_reports("RELIANCE")) == 1

    # 6. Full platform regressions (Phases 1–5 + OpenAPI)
    for ep in [
        "/api/health",
        "/api/rag/status",
        "/api/research/status",
        "/api/financial/coverage/RELIANCE",
        "/api/forecast/status",
        "/api/risk/status",
        "/api/platform/status",
        "/openapi.json",
    ]:
        assert client.get(ep).status_code == 200, f"Failed regression on {ep}"
