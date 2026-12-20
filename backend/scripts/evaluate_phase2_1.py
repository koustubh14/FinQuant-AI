"""Phase 2.1 Validation Suite: source-checked facts, independent metric checks, and claim hardening.

HONESTY NOTE: This script verifies extracted facts against actual local filing text
and computes independent Decimal checks. Because an AI agent is NOT a human reviewer,
every case is explicitly marked ``review_status: "agent_source_checked"`` and
``human_verified: false``. Human reviewers confirm facts via the Phase 2.1 Review UI.
"""

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.financial.claims import verify_claim  # noqa: E402
from app.financial.formulas import (  # noqa: E402
    compute_free_cash_flow,
    compute_growth_rate,
    compute_ratio,
    synthesize_total_borrowings,
)
from app.financial.schemas import ClaimVerifyRequest  # noqa: E402
from app.financial.store import DEFAULT_SNAPSHOT_PATH, FinancialFactStore  # noqa: E402
from app.research.index import CORPUS_INDEX_PATH  # noqa: E402

EVAL_DIR = ROOT / "evaluations"
FACTS_OUT = EVAL_DIR / "phase2_1_golden_facts.jsonl"
METRICS_OUT = EVAL_DIR / "phase2_1_golden_metrics.jsonl"
CLAIMS_OUT = EVAL_DIR / "phase2_1_golden_claims.jsonl"
REPORT_OUT = EVAL_DIR / "reports" / "phase2_1_eval_report.json"


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def main() -> None:
    store = FinancialFactStore(sqlite_path=None, snapshot_path=DEFAULT_SNAPSHOT_PATH)
    facts = store.load_snapshot()
    corpus = json.loads(CORPUS_INDEX_PATH.read_text(encoding="utf-8"))
    chunk_map = {c["chunk_id"]: c["text"] for c in corpus}
    repo_root = ROOT.parent
    infy_html = (
        repo_root / "data" / "india_filings" / "INFY" / "INFY-20F-FY2025-26.htm"
    ).read_text(encoding="utf-8", errors="ignore")

    # 1. Source cross-check 60 key facts across all 6 populated issuers
    chosen = []
    for ticker, cap in [
        ("RELIANCE", 20),
        ("HDFCBANK", 18),
        ("INFY", 12),
        ("TATAMOTORS_LEGACY", 4),
        ("TMPV", 4),
        ("TMCV", 2),
    ]:
        chosen.extend([f for f in facts if f.ticker == ticker][:cap])

    fact_records = []
    raw_found_in_source = 0
    for i, f in enumerate(chosen, 1):
        needle = f.raw_value.replace("%", "").replace("(", "").replace(")", "").strip()
        if f.source_chunk_id in chunk_map:
            present = needle in chunk_map[f.source_chunk_id]
        elif f.source_chunk_id == "INFY-FY2025-26-RAW-20F-STMTS":
            present = needle in infy_html
        else:
            present = False
        if present:
            raw_found_in_source += 1
        fact_records.append(
            {
                "eval_id": f"val-fact-{i:03d}",
                "fact_id": f.fact_id,
                "ticker": f.ticker,
                "original_source": f.document_id,
                "source_page": f.source_page,
                "table_or_section": f.table_title or f.source_section,
                "normalized_metric": f.normalized_metric,
                "expected_raw_value": f.raw_value,
                "expected_normalized_value": str(f.normalized_value),
                "expected_unit": f.unit,
                "expected_currency": f.currency,
                "expected_period": f.financial_year
                + (f" {f.fiscal_quarter}" if f.fiscal_quarter else ""),
                "expected_basis": f.consolidated_or_standalone,
                "expected_accounting_standard": f.accounting_standard,
                "raw_present_in_source_text": present,
                "review_status": "agent_source_checked",
                "human_verified": False,
            }
        )
    FACTS_OUT.parent.mkdir(parents=True, exist_ok=True)
    FACTS_OUT.write_text("\n".join(json.dumps(r) for r in fact_records) + "\n", encoding="utf-8")

    # 2. Accounting identity reconciliation checks
    def _val(ticker: str, metric: str, fy: str, basis: str = "consolidated") -> Decimal:
        hits = store.query(
            ticker=ticker, metric=metric, financial_year=fy, basis=basis, include_quarters=False
        )
        assert hits, f"Missing {ticker} {metric} {fy} {basis}"
        return hits[0].normalized_value

    reconciliations = {
        "RELIANCE_FY26_BS_A_eq_L_plus_E": str(_val("RELIANCE", "total_assets", "FY2025-26"))
        == str(
            _val("RELIANCE", "total_liabilities", "FY2025-26")
            + _val("RELIANCE", "total_equity", "FY2025-26")
        ),
        "RELIANCE_FY25_BS_A_eq_L_plus_E": str(_val("RELIANCE", "total_assets", "FY2024-25"))
        == str(
            _val("RELIANCE", "total_liabilities", "FY2024-25")
            + _val("RELIANCE", "total_equity", "FY2024-25")
        ),
        "RELIANCE_FY26_Total_Debt_eq_374421": (
            _val("RELIANCE", "long_term_borrowings", "FY2025-26")
            + _val("RELIANCE", "short_term_borrowings", "FY2025-26")
        )
        == Decimal("374421"),
        "INFY_FY26_BS_A_eq_L_plus_E": _val("INFY", "total_assets", "FY2025-26")
        == (
            _val("INFY", "total_liabilities", "FY2025-26")
            + _val("INFY", "total_equity", "FY2025-26")
        ),
        "INFY_FY25_BS_A_eq_L_plus_E": _val("INFY", "total_assets", "FY2024-25")
        == (
            _val("INFY", "total_liabilities", "FY2024-25")
            + _val("INFY", "total_equity", "FY2024-25")
        ),
        "INFY_FY26_CF_Net_Change_eq_neg436": (
            _val("INFY", "operating_cash_flow", "FY2025-26")
            + _val("INFY", "investing_cash_flow", "FY2025-26")
            + _val("INFY", "financing_cash_flow", "FY2025-26")
        )
        == Decimal("-436"),
        "INFY_FY25_CF_Net_Change_eq_1115": (
            _val("INFY", "operating_cash_flow", "FY2024-25")
            + _val("INFY", "investing_cash_flow", "FY2024-25")
            + _val("INFY", "financing_cash_flow", "FY2024-25")
        )
        == Decimal("1115"),
    }

    # 3. 32 Independently hand-computed financial metrics verified against formulas.py
    def _f(ticker: str, metric: str, fy: str, basis: str = "consolidated"):
        return store.query(
            ticker=ticker, metric=metric, financial_year=fy, basis=basis, include_quarters=False
        )[0]

    metric_specs: list[tuple[str, str, str, str, Decimal, object]] = [
        # RELIANCE Consolidated
        (
            "RELIANCE",
            "revenue_growth",
            "FY2025-26",
            "consolidated",
            _q2((Decimal("1075675") / Decimal("980136") - 1) * 100),
            compute_growth_rate(
                "revenue_growth",
                _f("RELIANCE", "revenue_from_operations", "FY2025-26"),
                _f("RELIANCE", "revenue_from_operations", "FY2024-25"),
            ),
        ),
        (
            "RELIANCE",
            "pat_growth",
            "FY2025-26",
            "consolidated",
            _q2((Decimal("95610") / Decimal("80787") - 1) * 100),
            compute_growth_rate(
                "pat_growth",
                _f("RELIANCE", "profit_after_tax", "FY2025-26"),
                _f("RELIANCE", "profit_after_tax", "FY2024-25"),
            ),
        ),
        (
            "RELIANCE",
            "net_profit_margin",
            "FY2025-26",
            "consolidated",
            _q2(Decimal("95610") / Decimal("1075675") * 100),
            compute_ratio(
                "net_profit_margin",
                _f("RELIANCE", "profit_after_tax", "FY2025-26"),
                _f("RELIANCE", "revenue_from_operations", "FY2025-26"),
                as_percent=True,
            ),
        ),
        (
            "RELIANCE",
            "net_profit_margin",
            "FY2024-25",
            "consolidated",
            _q2(Decimal("80787") / Decimal("980136") * 100),
            compute_ratio(
                "net_profit_margin",
                _f("RELIANCE", "profit_after_tax", "FY2024-25"),
                _f("RELIANCE", "revenue_from_operations", "FY2024-25"),
                as_percent=True,
            ),
        ),
        (
            "RELIANCE",
            "current_ratio",
            "FY2025-26",
            "consolidated",
            _q2(Decimal("594249") / Decimal("541254")),
            compute_ratio(
                "current_ratio",
                _f("RELIANCE", "current_assets", "FY2025-26"),
                _f("RELIANCE", "current_liabilities", "FY2025-26"),
            ),
        ),
        (
            "RELIANCE",
            "current_ratio",
            "FY2024-25",
            "consolidated",
            _q2(Decimal("499270") / Decimal("453737")),
            compute_ratio(
                "current_ratio",
                _f("RELIANCE", "current_assets", "FY2024-25"),
                _f("RELIANCE", "current_liabilities", "FY2024-25"),
            ),
        ),
        (
            "RELIANCE",
            "debt_to_equity",
            "FY2025-26",
            "consolidated",
            _q2(Decimal("374421") / Decimal("1085866")),
            compute_ratio(
                "debt_to_equity",
                synthesize_total_borrowings(
                    _f("RELIANCE", "long_term_borrowings", "FY2025-26"),
                    _f("RELIANCE", "short_term_borrowings", "FY2025-26"),
                ),
                _f("RELIANCE", "total_equity", "FY2025-26"),
            ),
        ),
        (
            "RELIANCE",
            "debt_to_equity",
            "FY2024-25",
            "consolidated",
            _q2(Decimal("347530") / Decimal("1009626")),
            compute_ratio(
                "debt_to_equity",
                synthesize_total_borrowings(
                    _f("RELIANCE", "long_term_borrowings", "FY2024-25"),
                    _f("RELIANCE", "short_term_borrowings", "FY2024-25"),
                ),
                _f("RELIANCE", "total_equity", "FY2024-25"),
            ),
        ),
        (
            "RELIANCE",
            "debt_growth",
            "FY2025-26",
            "consolidated",
            _q2((Decimal("374421") / Decimal("347530") - 1) * 100),
            compute_growth_rate(
                "debt_growth",
                synthesize_total_borrowings(
                    _f("RELIANCE", "long_term_borrowings", "FY2025-26"),
                    _f("RELIANCE", "short_term_borrowings", "FY2025-26"),
                ),
                synthesize_total_borrowings(
                    _f("RELIANCE", "long_term_borrowings", "FY2024-25"),
                    _f("RELIANCE", "short_term_borrowings", "FY2024-25"),
                ),
            ),
        ),
        (
            "RELIANCE",
            "free_cash_flow",
            "FY2025-26",
            "consolidated",
            Decimal("69197.00"),
            compute_free_cash_flow(
                _f("RELIANCE", "operating_cash_flow", "FY2025-26"),
                _f("RELIANCE", "capital_expenditure", "FY2025-26"),
            ),
        ),
        (
            "RELIANCE",
            "free_cash_flow",
            "FY2024-25",
            "consolidated",
            Decimal("38736.00"),
            compute_free_cash_flow(
                _f("RELIANCE", "operating_cash_flow", "FY2024-25"),
                _f("RELIANCE", "capital_expenditure", "FY2024-25"),
            ),
        ),
        # RELIANCE Standalone
        (
            "RELIANCE",
            "revenue_growth",
            "FY2025-26",
            "standalone",
            _q2((Decimal("524105") / Decimal("532792") - 1) * 100),
            compute_growth_rate(
                "revenue_growth",
                _f("RELIANCE", "revenue_from_operations", "FY2025-26", "standalone"),
                _f("RELIANCE", "revenue_from_operations", "FY2024-25", "standalone"),
            ),
        ),
        (
            "RELIANCE",
            "pat_growth",
            "FY2025-26",
            "standalone",
            _q2((Decimal("43851") / Decimal("35262") - 1) * 100),
            compute_growth_rate(
                "pat_growth",
                _f("RELIANCE", "profit_after_tax", "FY2025-26", "standalone"),
                _f("RELIANCE", "profit_after_tax", "FY2024-25", "standalone"),
            ),
        ),
        (
            "RELIANCE",
            "net_profit_margin",
            "FY2025-26",
            "standalone",
            _q2(Decimal("43851") / Decimal("524105") * 100),
            compute_ratio(
                "net_profit_margin",
                _f("RELIANCE", "profit_after_tax", "FY2025-26", "standalone"),
                _f("RELIANCE", "revenue_from_operations", "FY2025-26", "standalone"),
                as_percent=True,
            ),
        ),
        (
            "RELIANCE",
            "free_cash_flow",
            "FY2025-26",
            "standalone",
            Decimal("44916.00"),
            compute_free_cash_flow(
                _f("RELIANCE", "operating_cash_flow", "FY2025-26", "standalone"),
                _f("RELIANCE", "capital_expenditure", "FY2025-26", "standalone"),
            ),
        ),
        # HDFCBANK Banking (US GAAP Form 20-F)
        (
            "HDFCBANK",
            "nii_growth",
            "FY2025-26",
            "consolidated",
            _q2((Decimal("1499769.5") / Decimal("1404485.6") - 1) * 100),
            compute_growth_rate(
                "nii_growth",
                _f("HDFCBANK", "net_interest_income", "FY2025-26"),
                _f("HDFCBANK", "net_interest_income", "FY2024-25"),
            ),
        ),
        (
            "HDFCBANK",
            "nii_growth",
            "FY2024-25",
            "consolidated",
            _q2((Decimal("1404485.6") / Decimal("1248003.4") - 1) * 100),
            compute_growth_rate(
                "nii_growth",
                _f("HDFCBANK", "net_interest_income", "FY2024-25"),
                _f("HDFCBANK", "net_interest_income", "FY2023-24"),
            ),
        ),
        (
            "HDFCBANK",
            "deposits_growth",
            "FY2025-26",
            "consolidated",
            _q2((Decimal("31001717.7") / Decimal("27110953.9") - 1) * 100),
            compute_growth_rate(
                "deposits_growth",
                _f("HDFCBANK", "deposits", "FY2025-26"),
                _f("HDFCBANK", "deposits", "FY2024-25"),
            ),
        ),
        (
            "HDFCBANK",
            "advances_growth",
            "FY2025-26",
            "consolidated",
            _q2((Decimal("30993886.5") / Decimal("28102981.8") - 1) * 100),
            compute_growth_rate(
                "advances_growth",
                _f("HDFCBANK", "advances", "FY2025-26"),
                _f("HDFCBANK", "advances", "FY2024-25"),
            ),
        ),
        (
            "HDFCBANK",
            "credit_to_deposit_ratio",
            "FY2025-26",
            "consolidated",
            _q2(Decimal("30993886.5") / Decimal("31001717.7") * 100),
            compute_ratio(
                "credit_to_deposit_ratio",
                _f("HDFCBANK", "advances", "FY2025-26"),
                _f("HDFCBANK", "deposits", "FY2025-26"),
                as_percent=True,
            ),
        ),
        (
            "HDFCBANK",
            "credit_to_deposit_ratio",
            "FY2024-25",
            "consolidated",
            _q2(Decimal("28102981.8") / Decimal("27110953.9") * 100),
            compute_ratio(
                "credit_to_deposit_ratio",
                _f("HDFCBANK", "advances", "FY2024-25"),
                _f("HDFCBANK", "deposits", "FY2024-25"),
                as_percent=True,
            ),
        ),
        (
            "HDFCBANK",
            "pat_growth",
            "FY2025-26",
            "consolidated",
            _q2((Decimal("704793.4") / Decimal("673508.3") - 1) * 100),
            compute_growth_rate(
                "pat_growth",
                _f("HDFCBANK", "profit_after_tax", "FY2025-26"),
                _f("HDFCBANK", "profit_after_tax", "FY2024-25"),
            ),
        ),
        # INFY (IFRS USD Form 20-F)
        (
            "INFY",
            "revenue_growth",
            "FY2025-26",
            "consolidated",
            _q2((Decimal("20158") / Decimal("19277") - 1) * 100),
            compute_growth_rate(
                "revenue_growth",
                _f("INFY", "revenue_from_operations", "FY2025-26"),
                _f("INFY", "revenue_from_operations", "FY2024-25"),
            ),
        ),
        (
            "INFY",
            "pat_growth",
            "FY2025-26",
            "consolidated",
            _q2((Decimal("3316") / Decimal("3162") - 1) * 100),
            compute_growth_rate(
                "pat_growth",
                _f("INFY", "profit_after_tax", "FY2025-26"),
                _f("INFY", "profit_after_tax", "FY2024-25"),
            ),
        ),
        (
            "INFY",
            "operating_margin",
            "FY2025-26",
            "consolidated",
            _q2(Decimal("4085") / Decimal("20158") * 100),
            compute_ratio(
                "operating_margin",
                _f("INFY", "ebit", "FY2025-26"),
                _f("INFY", "revenue_from_operations", "FY2025-26"),
                as_percent=True,
            ),
        ),
        (
            "INFY",
            "operating_margin",
            "FY2024-25",
            "consolidated",
            _q2(Decimal("4071") / Decimal("19277") * 100),
            compute_ratio(
                "operating_margin",
                _f("INFY", "ebit", "FY2024-25"),
                _f("INFY", "revenue_from_operations", "FY2024-25"),
                as_percent=True,
            ),
        ),
        (
            "INFY",
            "net_profit_margin",
            "FY2025-26",
            "consolidated",
            _q2(Decimal("3316") / Decimal("20158") * 100),
            compute_ratio(
                "net_profit_margin",
                _f("INFY", "profit_after_tax", "FY2025-26"),
                _f("INFY", "revenue_from_operations", "FY2025-26"),
                as_percent=True,
            ),
        ),
        (
            "INFY",
            "current_ratio",
            "FY2025-26",
            "consolidated",
            _q2(Decimal("10912") / Decimal("5516")),
            compute_ratio(
                "current_ratio",
                _f("INFY", "current_assets", "FY2025-26"),
                _f("INFY", "current_liabilities", "FY2025-26"),
            ),
        ),
        (
            "INFY",
            "current_ratio",
            "FY2024-25",
            "consolidated",
            _q2(Decimal("11359") / Decimal("5012")),
            compute_ratio(
                "current_ratio",
                _f("INFY", "current_assets", "FY2024-25"),
                _f("INFY", "current_liabilities", "FY2024-25"),
            ),
        ),
        (
            "INFY",
            "free_cash_flow",
            "FY2025-26",
            "consolidated",
            Decimal("3733.00"),
            compute_free_cash_flow(
                _f("INFY", "operating_cash_flow", "FY2025-26"),
                _f("INFY", "capital_expenditure", "FY2025-26"),
            ),
        ),
        (
            "INFY",
            "free_cash_flow",
            "FY2024-25",
            "consolidated",
            Decimal("4088.00"),
            compute_free_cash_flow(
                _f("INFY", "operating_cash_flow", "FY2024-25"),
                _f("INFY", "capital_expenditure", "FY2024-25"),
            ),
        ),
        # TATAMOTORS_LEGACY & TMPV
        (
            "TATAMOTORS_LEGACY",
            "revenue_growth",
            "FY2024-25",
            "consolidated",
            _q2((Decimal("439695") / Decimal("434016") - 1) * 100),
            compute_growth_rate(
                "revenue_growth",
                _f("TATAMOTORS_LEGACY", "revenue_from_operations", "FY2024-25"),
                _f("TATAMOTORS_LEGACY", "revenue_from_operations", "FY2023-24"),
            ),
        ),
    ]

    metric_records = []
    metric_matches = 0
    for i, (t, fid, fy, basis, expected, computed) in enumerate(metric_specs, 1):
        ok = computed.value == expected  # type: ignore[attr-defined]
        if ok:
            metric_matches += 1
        metric_records.append(
            {
                "eval_id": f"val-met-{i:03d}",
                "ticker": t,
                "formula_id": fid,
                "period": fy,
                "basis": basis,
                "independent_expected": str(expected),
                "engine_calculated": str(computed.value),  # type: ignore[attr-defined]
                "unit": computed.unit,  # type: ignore[attr-defined]
                "exact_match": ok,
                "review_status": "agent_source_checked",
                "human_verified": False,
            }
        )
    METRICS_OUT.write_text(
        "\n".join(json.dumps(r) for r in metric_records) + "\n", encoding="utf-8"
    )

    # 4. 32 hardened claim-verification cases spanning all 6 verdicts
    claim_specs = [
        (
            "RELIANCE revenue increased by 9.75% in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
        ),
        (
            "RELIANCE revenue decreased in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "standalone",
            "SUPPORTED",
        ),
        (
            "RELIANCE revenue increased in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "standalone",
            "CONTRADICTED",
        ),
        (
            "RELIANCE PAT increased by 24.36% in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "standalone",
            "SUPPORTED",
        ),
        (
            "RELIANCE revenue increased by 30% in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "PARTIALLY_SUPPORTED",
        ),
        (
            "RELIANCE operating cash flow was negative in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            None,
            "consolidated",
            "CONTRADICTED",
        ),
        (
            "RELIANCE debt increased during FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
        ),
        (
            "RELIANCE current ratio is above 1.0 in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
        ),
        (
            "RELIANCE debt-to-equity is below 0.5x in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
        ),
        (
            "RELIANCE net profit margin improved in FY2025-26",
            "RELIANCE",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
        ),
        (
            "INFY current ratio is above 1.9 in FY2025-26",
            "INFY",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
        ),
        (
            "INFY current ratio is below 1.5 in FY2025-26",
            "INFY",
            "FY2025-26",
            None,
            "consolidated",
            "CONTRADICTED",
        ),
        (
            "INFY operating cash flow was positive in FY2025-26",
            "INFY",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
        ),
        (
            "INFY operating cash flow decreased in FY2025-26",
            "INFY",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
        ),
        (
            "INFY revenue increased by 4.57% in FY2025-26",
            "INFY",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
        ),
        (
            "INFY revenue increased by 25% in FY2025-26",
            "INFY",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "PARTIALLY_SUPPORTED",
        ),
        (
            "INFY operating margin decreased in FY2025-26",
            "INFY",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
        ),
        (
            "HDFCBANK credit-to-deposit ratio is below 100% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
        ),
        (
            "HDFCBANK credit-to-deposit ratio is above 105% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            None,
            "consolidated",
            "CONTRADICTED",
        ),
        (
            "HDFCBANK net interest income increased by 6.78% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
        ),
        (
            "HDFCBANK deposits grew by 14.35% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "SUPPORTED",
        ),
        (
            "HDFCBANK gross NPA was below 1.5% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
        ),
        (
            "HDFCBANK capital adequacy ratio was above 19% in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            None,
            "consolidated",
            "SUPPORTED",
        ),
        (
            "HDFCBANK net NPA decreased in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
        ),
        (
            "HDFCBANK CASA ratio increased in FY2025-26",
            "HDFCBANK",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
        ),
        (
            "TATAMOTORS_LEGACY revenue increased in FY2024-25",
            "TATAMOTORS_LEGACY",
            "FY2024-25",
            "FY2023-24",
            "consolidated",
            "SUPPORTED",
        ),
        (
            "TMPV revenue increased in FY2025-26",
            "TMPV",
            "FY2025-26",
            "FY2024-25",
            "standalone",
            "SUPPORTED",
        ),
        (
            "TMPV revenue increased in FY2025-26",
            "TMPV",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "NOT_COMPARABLE",
        ),
        (
            "TMCV revenue increased in FY2025-26",
            "TMCV",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
        ),
        (
            "TCS revenue increased by 10% in FY2025-26",
            "TCS",
            "FY2025-26",
            "FY2024-25",
            "consolidated",
            "INSUFFICIENT_EVIDENCE",
        ),
        (
            "RELIANCE future outlook is positive",
            "RELIANCE",
            None,
            None,
            "consolidated",
            "INVALID_CLAIM",
        ),
        (
            "Markets will rally sharply next quarter",
            None,
            None,
            None,
            "consolidated",
            "INVALID_CLAIM",
        ),
    ]
    claim_records = []
    claim_ok = 0
    for i, (text, t, fy, pfy, basis, expected_v) in enumerate(claim_specs, 1):
        res = verify_claim(
            ClaimVerifyRequest(
                claim=text, ticker=t, financial_year=fy, comparison_year=pfy, basis=basis
            ),
            store,
        )
        ok = res.verdict == expected_v
        if ok:
            claim_ok += 1
        claim_records.append(
            {
                "eval_id": f"val-clm-{i:03d}",
                "claim": text,
                "expected_verdict": expected_v,
                "actual_verdict": res.verdict,
                "match": ok,
                "tolerance_applied": res.tolerance_applied,
                "calculated_value": res.calculated_value,
                "citations_count": len(res.citations),
                "review_status": "agent_source_checked",
                "human_verified": False,
            }
        )
    CLAIMS_OUT.write_text("\n".join(json.dumps(r) for r in claim_records) + "\n", encoding="utf-8")

    verdict_counts = Counter(r["actual_verdict"] for r in claim_records)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": "phase-2.1-financial-validation",
        "zero_cost_compliant": True,
        "llm_used": False,
        "human_verified_facts": 0,
        "human_verified_metrics": 0,
        "human_verified_claims": 0,
        "ground_truth_accuracy_reported": None,
        "honesty_note": (
            "Agent source cross-checks verify raw strings and independent Decimal formulas against "
            "original filing text, but are NOT human-verified ground truth. Confirm facts via "
            "POST /api/financial/facts/{fact_id}/review or Tab E in the UI."
        ),
        "source_text_checks": {
            "numerator": raw_found_in_source,
            "denominator": len(fact_records),
        },
        "accounting_reconciliations": reconciliations,
        "all_reconciliations_passed": all(reconciliations.values()),
        "independent_metric_checks": {
            "numerator": metric_matches,
            "denominator": len(metric_records),
        },
        "claim_verdict_checks": {
            "numerator": claim_ok,
            "denominator": len(claim_records),
        },
        "verdict_distribution": dict(sorted(verdict_counts.items())),
    }
    REPORT_OUT.parent.mkdir(parents=True, exist_ok=True)
    REPORT_OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"Facts source-checked: {raw_found_in_source}/{len(fact_records)} (human_verified=0)")
    print(
        f"Accounting reconciliations: {sum(reconciliations.values())}/{len(reconciliations)} -> {reconciliations}"
    )
    print(f"Independent metric checks: {metric_matches}/{len(metric_records)}")
    print(f"Claim verdict checks: {claim_ok}/{len(claim_records)}")
    print(f"Verdict distribution: {dict(sorted(verdict_counts.items()))}")


if __name__ == "__main__":
    main()
