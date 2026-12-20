"""Generate draft (unreviewed) Phase 2 evaluation JSONL datasets & run deterministic benchmark.

IMPORTANT: Every generated label is explicitly marked ``review_status: "draft"`` and
``human_verified: false``. Draft cases are NOT ground truth until human-reviewed.
"""

import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.financial.claims import verify_claim  # noqa: E402
from app.financial.schemas import ClaimVerifyRequest  # noqa: E402
from app.financial.store import DEFAULT_SNAPSHOT_PATH, FinancialFactStore  # noqa: E402

EVAL_DIR = ROOT / "evaluations"
FACTS_DRAFT_PATH = EVAL_DIR / "financial_facts_draft.jsonl"
CLAIMS_DRAFT_PATH = EVAL_DIR / "claim_verification_draft.jsonl"
REPORT_PATH = EVAL_DIR / "reports" / "phase2_eval_report.json"


def build_facts_draft(store: FinancialFactStore) -> list[dict]:
    facts = store.all_facts()
    # Select balanced ≥60 draft structured financial fact review cases across all 6 populated issuers
    selected = []
    for ticker in ["RELIANCE", "HDFCBANK", "INFY", "TATAMOTORS_LEGACY", "TMPV", "TMCV"]:
        tf = [f for f in facts if f.ticker == ticker]
        # Cap RELIANCE/HDFCBANK so every issuer is represented cleanly (total ~72)
        cap = 22 if ticker in {"RELIANCE", "HDFCBANK"} else len(tf)
        for f in tf[:cap]:
            selected.append(
                {
                    "eval_id": f"fact-{len(selected) + 1:03d}",
                    "fact_id": f.fact_id,
                    "ticker": f.ticker,
                    "company_id": f.company_id,
                    "normalized_metric": f.normalized_metric,
                    "statement_type": f.statement_type,
                    "financial_year": f.financial_year,
                    "fiscal_quarter": f.fiscal_quarter,
                    "basis": f.consolidated_or_standalone,
                    "accounting_standard": f.accounting_standard,
                    "extracted_raw_value": f.raw_value,
                    "extracted_normalized_value": str(f.normalized_value),
                    "currency": f.currency,
                    "unit": f.unit,
                    "document_id": f.document_id,
                    "source_page": f.source_page,
                    "source_chunk_id": f.source_chunk_id,
                    "source_url": f.source_document_url,
                    "audit_status": f.audit_status,
                    "review_status": "draft",
                    "human_verified": False,
                    "reviewer_notes": "Verify value, unit, currency, basis, and page against official PDF/20-F.",
                }
            )
    FACTS_DRAFT_PATH.parent.mkdir(parents=True, exist_ok=True)
    FACTS_DRAFT_PATH.write_text("\n".join(json.dumps(x) for x in selected) + "\n", encoding="utf-8")
    return selected


def build_claims_draft() -> list[dict]:
    # 54 diverse deterministic claim-verification cases (explicitly marked draft / unreviewed!)
    raw_cases: list[tuple[str, str | None, str | None, str | None, str, str, str]] = [
        # --- RELIANCE (FY2025-26 vs FY2024-25 consolidated IndAS) ---
        (
            "RELIANCE revenue increased by 9.75% in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "growth_exact",
        ),
        (
            "RELIANCE revenue increased by 30% in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "PARTIALLY_SUPPORTED",
            "growth_overstated",
        ),
        (
            "RELIANCE revenue decreased by 5% in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "CONTRADICTED",
            "growth_wrong_direction",
        ),
        (
            "RELIANCE revenue increased during FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "direction",
        ),
        (
            "RELIANCE PAT increased by 18.35% in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "pat_growth",
        ),
        (
            "RELIANCE PAT declined in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "CONTRADICTED",
            "pat_direction",
        ),
        (
            "RELIANCE PAT increased by 40% in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "PARTIALLY_SUPPORTED",
            "pat_overstated",
        ),
        (
            "RELIANCE debt increased during FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "debt_direction",
        ),
        (
            "RELIANCE debt decreased during FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "CONTRADICTED",
            "debt_wrong_dir",
        ),
        (
            "RELIANCE operating cash flow was negative in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            None,
            "consolidated",
            "CONTRADICTED",
            "cfo_sign",
        ),
        (
            "RELIANCE operating cash flow was positive in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
            "cfo_sign",
        ),
        (
            "RELIANCE net profit margin improved in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "margin_trend",
        ),
        (
            "RELIANCE net profit margin declined in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "CONTRADICTED",
            "margin_wrong_trend",
        ),
        (
            "RELIANCE current ratio is above 1.0 in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
            "ratio_threshold",
        ),
        (
            "RELIANCE current ratio is below 1.0 in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            None,
            "consolidated",
            "CONTRADICTED",
            "ratio_threshold",
        ),
        (
            "RELIANCE debt-to-equity is below 0.5x in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
            "de_threshold",
        ),
        (
            "RELIANCE debt-to-equity is above 1.0x in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            None,
            "consolidated",
            "CONTRADICTED",
            "de_threshold",
        ),
        (
            "RELIANCE total assets increased during FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "bs_direction",
        ),
        (
            "RELIANCE total equity increased during FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "bs_direction",
        ),
        (
            "RELIANCE operating cash flow increased during FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "cf_direction",
        ),
        # Basis mismatch test on RELIANCE (standalone vs consolidated)
        (
            "RELIANCE revenue increased in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "standalone",
            "NOT_COMPARABLE",
            "basis_mismatch",
        ),
        # --- HDFCBANK (Banking family, SEC 20-F US GAAP) ---
        (
            "HDFCBANK net interest income increased by 6.78% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "nii_growth",
        ),
        (
            "HDFCBANK net interest income declined in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "CONTRADICTED",
            "nii_wrong_dir",
        ),
        (
            "HDFCBANK deposits grew by 14.35% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "deposits_growth",
        ),
        (
            "HDFCBANK deposits decreased in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "CONTRADICTED",
            "deposits_wrong_dir",
        ),
        (
            "HDFCBANK advances increased during FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "advances_dir",
        ),
        (
            "HDFCBANK gross NPA decreased in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "gnpa_trend",
        ),
        (
            "HDFCBANK gross NPA was below 1.5% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
            "gnpa_threshold",
        ),
        (
            "HDFCBANK gross NPA was above 2.0% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            None,
            "consolidated",
            "CONTRADICTED",
            "gnpa_threshold",
        ),
        (
            "HDFCBANK capital adequacy ratio increased in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "car_trend",
        ),
        (
            "HDFCBANK capital adequacy ratio was above 18% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
            "car_threshold",
        ),
        (
            "HDFCBANK net interest margin decreased in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "nim_trend",
        ),
        (
            "HDFCBANK net interest margin increased in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "CONTRADICTED",
            "nim_wrong_trend",
        ),
        (
            "HDFCBANK net NPA decreased in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
            "missing_nnpa",
        ),
        (
            "HDFCBANK CASA ratio increased in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
            "missing_casa",
        ),
        (
            "HDFCBANK net income increased in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "bank_pat",
        ),
        # --- INFY (SEC 20-F IFRS USD) ---
        (
            "INFY revenue increased by 4.57% in FY2025-26",
            "INFY",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "infy_rev_usd",
        ),
        (
            "INFY revenue increased by 25% in FY2025-26",
            "INFY",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "PARTIALLY_SUPPORTED",
            "infy_rev_over",
        ),
        (
            "INFY net profit increased in FY2025-26",
            "INFY",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "infy_pat",
        ),
        (
            "INFY operating margin decreased in FY2025-26",
            "INFY",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "infy_opm",
        ),
        (
            "INFY operating margin improved in FY2025-26",
            "INFY",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "CONTRADICTED",
            "infy_opm_wrong",
        ),
        (
            "INFY current ratio is above 2.0 in FY2025-26",
            "INFY",
            "FY2025-26",
            None,
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
            "infy_missing_bs",
        ),
        # --- TATAMOTORS_LEGACY (pre-demerger) ---
        (
            "TATAMOTORS_LEGACY revenue increased during FY2024-25",
            "TATAMOTORS_LEGACY",
            "FY2024-25",
            "FY2023-24",
            "consolidated",
            "SUPPORTED",
            "tml_rev",
        ),
        (
            "TATAMOTORS_LEGACY operating profit increased during FY2024-25",
            "TATAMOTORS_LEGACY",
            "FY2024-25",
            "FY2023-24",
            "consolidated",
            "CONTRADICTED",
            "tml_ebit_down",
        ),
        (
            "TATAMOTORS_LEGACY revenue increased during FY2025-26",
            "TATAMOTORS_LEGACY",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
            "tml_post_demerger_gap",
        ),
        # --- TMPV & TMCV (post-demerger isolation) ---
        (
            "TMPV revenue increased during FY2025-26",
            "TMPV",
            "FY2025-26",
            "FY2024-25",
            "standalone",
            "SUPPORTED",
            "tmpv_sa_rev",
        ),
        (
            "TMPV operating cash flow decreased during FY2025-26",
            "TMPV",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
            "tmpv_cf_demerger",
        ),
        (
            "TMPV operating cash flow was negative in FY2025-26",
            "TMPV",
            "FY2025-26",
            None,
            "consolidated",
            "CONTRADICTED",
            "tmpv_cf_sign",
        ),
        (
            "TMPV revenue increased during FY2025-26",
            "TMPV",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "NOT_COMPARABLE",
            "tmpv_basis_mismatch",
        ),
        (
            "TMCV revenue increased during FY2025-26",
            "TMCV",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
            "tmcv_annual_missing",
        ),
        # --- TCS (unindexed issuer -> MUST abstain, NOT contradict) ---
        (
            "TCS revenue increased by 10% in FY2025-26",
            "TCS",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
            "tcs_unindexed",
        ),
        (
            "TCS net profit declined in FY2025-26",
            "TCS",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
            "tcs_unindexed",
        ),
        # --- Invalid / unparseable claims ---
        (
            "This company will outperform the market next year",
            None,
            None,
            None,
            "consolidated",
            "INVALID_CLAIM",
            "unparseable_opinion",
        ),
        (
            "RELIANCE outlook looks very bullish",
            "RELIANCE",
            None,
            None,
            "consolidated",
            "INVALID_CLAIM",
            "no_metric",
        ),
    ]

    cases = []
    for i, (claim, ticker, fy, prev_fy, basis, expected_verdict, category) in enumerate(
        raw_cases, 1
    ):
        cases.append(
            {
                "eval_id": f"clm-{i:03d}",
                "claim": claim,
                "ticker": ticker,
                "financial_year": fy,
                "comparison_year": prev_fy,
                "basis": basis,
                "draft_expected_verdict": expected_verdict,
                "category": category,
                "review_status": "draft",
                "human_verified": False,
            }
        )
    CLAIMS_DRAFT_PATH.write_text("\n".join(json.dumps(x) for x in cases) + "\n", encoding="utf-8")
    return cases


def main() -> None:
    store = FinancialFactStore(sqlite_path=None, snapshot_path=DEFAULT_SNAPSHOT_PATH)
    store.load_snapshot()
    fact_cases = build_facts_draft(store)
    claim_cases = build_claims_draft()

    t0 = time.perf_counter()
    results = []
    draft_match = 0
    with_citations = 0
    abstention_ok = 0
    abstention_total = 0

    for c in claim_cases:
        req = ClaimVerifyRequest(
            claim=c["claim"],
            ticker=c["ticker"],
            financial_year=c["financial_year"],
            comparison_year=c["comparison_year"],
            basis=c["basis"],
        )
        res = verify_claim(req, store)
        matched = res.verdict == c["draft_expected_verdict"]
        if matched:
            draft_match += 1
        if res.citations:
            with_citations += 1
        if c["draft_expected_verdict"] in {
            "INSUFFICIENT_EVIDENCE",
            "NOT_COMPARABLE",
            "INVALID_CLAIM",
        }:
            abstention_total += 1
            if res.verdict == c["draft_expected_verdict"]:
                abstention_ok += 1
        results.append(
            {
                "eval_id": c["eval_id"],
                "claim": c["claim"],
                "draft_expected": c["draft_expected_verdict"],
                "actual_verdict": res.verdict,
                "matches_draft": matched,
                "citations_count": len(res.citations),
                "calculated_value": res.calculated_value,
            }
        )
    elapsed_ms = (time.perf_counter() - t0) * 1000

    verdict_dist = Counter(r["actual_verdict"] for r in results)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": "phase-2-financial-intelligence",
        "zero_cost_compliant": True,
        "llm_used": False,
        "human_verified_facts": 0,
        "total_draft_facts": len(fact_cases),
        "human_verified_claims": 0,
        "total_draft_claims": len(claim_cases),
        "ground_truth_accuracy_reported": None,
        "note": (
            "All evaluation labels are DRAFT (unreviewed). Do NOT cite draft self-consistency "
            "as human-verified ground-truth accuracy."
        ),
        "draft_claim_consistency": {
            "numerator": draft_match,
            "denominator": len(claim_cases),
            "ratio": round(draft_match / len(claim_cases), 4),
        },
        "abstention_and_guard_consistency": {
            "numerator": abstention_ok,
            "denominator": abstention_total,
            "ratio": round(abstention_ok / abstention_total, 4) if abstention_total else None,
        },
        "claims_with_citations": {
            "numerator": with_citations,
            "denominator": len(claim_cases),
        },
        "verdict_distribution": dict(sorted(verdict_dist.items())),
        "total_runtime_ms": round(elapsed_ms, 2),
        "avg_claim_latency_ms": round(elapsed_ms / len(claim_cases), 3),
        "mismatches": [r for r in results if not r["matches_draft"]],
        "results": results,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"Draft facts written: {len(fact_cases)} (human_verified=0)")
    print(f"Draft claims written: {len(claim_cases)} (human_verified=0)")
    print(f"Draft claim consistency: {draft_match}/{len(claim_cases)}")
    print(f"Abstention/guard consistency: {abstention_ok}/{abstention_total}")
    print(f"Claims with citations: {with_citations}/{len(claim_cases)}")
    print(f"Verdict distribution: {dict(sorted(verdict_dist.items()))}")
    print(f"Runtime: {elapsed_ms:.2f} ms ({elapsed_ms / len(claim_cases):.3f} ms/claim)")
    if report["mismatches"]:
        print("MISMATCHES:")
        for m in report["mismatches"]:
            print(" ", m)


if __name__ == "__main__":
    main()
