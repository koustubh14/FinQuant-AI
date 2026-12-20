"""Evaluation runner for Phase 1 India-First Financial Evidence Intelligence.

Strictly separates unreviewed draft cases from human-verified ground truth.
Measures cross-company leakage, cross-period leakage, abstention, citation precision,
retrieval latency, and indexing failures with explicit numerators and denominators.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.rag.evaluation import compute_retrieval_metrics  # noqa: E402
from app.research.index import IndiaResearchIndex  # noqa: E402
from app.research.schemas import ResearchSearchRequest  # noqa: E402


def main() -> None:
    golden_path = BACKEND / "evaluations" / "india_research_golden_set.jsonl"
    cases = [
        json.loads(line)
        for line in golden_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    idx = IndiaResearchIndex(faiss_dir=ROOT / "data" / "india_faiss_index")

    human_verified = [c for c in cases if c.get("human_verified_label")]
    cross_company_leaks = 0
    cross_company_checks = 0
    cross_period_leaks = 0
    cross_period_checks = 0
    abstention_correct = 0
    abstention_total = 0
    citation_valid = 0
    citation_total = 0
    latencies: list[float] = []
    retrieval_scores: list[dict[str, float]] = []

    for case in cases:
        req = ResearchSearchRequest(
            query=case["query"],
            ticker=case["expected_company"],
            financial_years=[case["expected_period"]] if case.get("expected_period") else [],
            document_types=[case["expected_document_type"]]
            if case.get("expected_document_type")
            else [],
            strategy="rrf_reranked",
            top_k=5,
        )
        res = idx.search(req)
        latencies.append(res.retrieval_ms + res.rerank_ms)

        # Cross-company leakage check
        cross_company_checks += 1
        if any(item.ticker.upper() != case["expected_company"].upper() for item in res.results):
            cross_company_leaks += 1

        # Cross-period leakage check
        if case.get("expected_period"):
            cross_period_checks += 1
            if any(
                item.financial_year.upper() != case["expected_period"].upper()
                for item in res.results
            ):
                cross_period_leaks += 1

        # Citation traceability check
        for item in res.results:
            citation_total += 1
            if item.chunk_id in idx.chunk_by_id and item.document_id in idx.doc_by_id:
                citation_valid += 1

        # Abstention check on clearly unavailable / inaccessible / injected cases
        if not case["expected_answerability"]:
            abstention_total += 1
            if res.status in {"no_documents", "evidence_not_found", "blocked"}:
                abstention_correct += 1

        # Only compute IR ground-truth metrics when HUMAN-VERIFIED chunk IDs exist
        if case.get("human_verified_label") and case.get("relevant_chunk_ids"):
            retrieval_scores.append(
                compute_retrieval_metrics(
                    [r.chunk_id for r in res.results],
                    case["relevant_chunk_ids"],
                    k=5,
                )
            )

    failed_docs = [
        d.document_id
        for d in idx.documents
        if d.extraction_status in {"failed_download", "failed_extraction", "inaccessible"}
    ]

    report = {
        "corpus": "india-phase-1",
        "golden_set": "backend/evaluations/india_research_golden_set.jsonl",
        "total_cases": len(cases),
        "human_verified_cases": f"{len(human_verified)}/{len(cases)}",
        "draft_unreviewed_cases": f"{len(cases) - len(human_verified)}/{len(cases)}",
        "retrieval_ground_truth_note": (
            "Precision@K, Recall@K, Hit Rate@K, MRR@K, and nDCG@K are reported as null until "
            "draft labels are reviewed and marked human_verified_label=true."
        ),
        "ir_metrics": None
        if not retrieval_scores
        else {
            k: round(sum(s[k] for s in retrieval_scores) / len(retrieval_scores), 4)
            for k in retrieval_scores[0]
        },
        "cross_company_leakage": f"{cross_company_leaks}/{cross_company_checks}",
        "cross_period_leakage": f"{cross_period_leaks}/{cross_period_checks}",
        "citation_traceability": f"{citation_valid}/{citation_total}" if citation_total else "0/0",
        "abstention_accuracy": (
            f"{abstention_correct}/{abstention_total} "
            f"({round(abstention_correct / abstention_total, 4)})"
            if abstention_total
            else "0/0"
        ),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "indexed_documents": len(
            [
                d
                for d in idx.documents
                if d.extraction_status in {"extracted", "partial_ocr_required"}
            ]
        ),
        "indexed_chunks": len(idx.chunks),
        "failed_or_inaccessible_documents": len(failed_docs),
        "failed_document_ids": failed_docs,
    }

    out_path = BACKEND / "evaluations" / "reports" / "india_phase1_eval_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
