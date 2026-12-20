"""Reproducible zero-cost RAG evaluation runner comparing BM25, TF-IDF, and Hybrid retrieval.

Computes deterministic Precision@K, Recall@K, Hit Rate@K, MRR@K, nDCG@K, citation precision,
abstention accuracy with explicit denominators, and latency statistics.
Uses zero external APIs, zero LLMs, and repository-relative paths.
"""

import argparse
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import settings  # noqa: E402
from app.rag.evaluation import (  # noqa: E402
    aggregate_metrics,
    citation_precision,
    compute_retrieval_metrics,
    is_abstention_status,
    load_golden_set,
)
from app.rag.schemas import RAGAskRequest, RetrievalStrategy  # noqa: E402
from app.rag.service import FinancialRAGService  # noqa: E402


def _evaluate_strategy(
    service: FinancialRAGService,
    examples: list,
    *,
    strategy: RetrievalStrategy,
    k: int,
) -> tuple[dict, list[dict]]:
    rows: list[dict] = []
    answerable_total = sum(1 for ex in examples if ex.expected_answerable)
    unanswerable_total = sum(1 for ex in examples if not ex.expected_answerable)

    for ex in examples:
        t0 = time.perf_counter()
        response = service.ask(
            RAGAskRequest(
                ticker=ex.ticker,
                question=ex.question,
                top_k=k,
                strategy=strategy,
            )
        )
        wall_ms = round((time.perf_counter() - t0) * 1000, 2)
        retrieved_ids = [ev.chunk_id for ev in response.evidence]
        cited_ids = [c.chunk_id for c in response.citations]
        abstained = is_abstention_status(response.status)

        row: dict = {
            "strategy": strategy,
            "id": ex.id,
            "ticker": ex.ticker,
            "category": ex.category,
            "expected_answerable": ex.expected_answerable,
            "status": response.status,
            "abstained": abstained,
            "abstention_correct": abstained == (not ex.expected_answerable),
            "retrieved_count": len(retrieved_ids),
            "cited_count": len(cited_ids),
            "citation_precision": citation_precision(cited_ids, retrieved_ids),
            "retrieval_ms": response.latency.retrieval_ms,
            "extraction_ms": response.latency.extraction_ms,
            "total_ms": response.latency.total_ms or wall_ms,
        }

        if ex.expected_answerable and ex.relevant_chunk_ids:
            row.update(compute_retrieval_metrics(retrieved_ids, ex.relevant_chunk_ids, k=k))
        else:
            for metric in [
                f"precision@{k}",
                f"recall@{k}",
                f"hit_rate@{k}",
                f"mrr@{k}",
                f"ndcg@{k}",
            ]:
                row[metric] = None

        rows.append(row)

    metric_keys = [
        f"precision@{k}",
        f"recall@{k}",
        f"hit_rate@{k}",
        f"mrr@{k}",
        f"ndcg@{k}",
        "citation_precision",
        "retrieval_ms",
        "extraction_ms",
        "total_ms",
    ]
    summary_metrics = aggregate_metrics(rows, metric_keys)
    retrieval_evaluated = sum(1 for r in rows if r.get(f"precision@{k}") is not None)
    citation_evaluated = sum(1 for r in rows if r.get("citation_precision") is not None)
    abstention_correct = sum(1 for r in rows if r["abstention_correct"])
    unanswerable_correct = sum(
        1 for r in rows if (not r["expected_answerable"]) and r["abstention_correct"]
    )

    summary = {
        "strategy": strategy,
        "examples_total": len(examples),
        "answerable_total": answerable_total,
        "unanswerable_total": unanswerable_total,
        "retrieval_evaluated": f"{retrieval_evaluated}/{answerable_total}",
        "citation_evaluated": f"{citation_evaluated}/{answerable_total}",
        "overall_answerability_accuracy": round(abstention_correct / len(examples), 4)
        if examples
        else None,
        "abstention_evaluated": f"{unanswerable_correct}/{unanswerable_total}",
        "abstention_accuracy": round(unanswerable_correct / unanswerable_total, 4)
        if unanswerable_total
        else None,
        "metrics": summary_metrics,
    }
    return summary, rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate zero-cost FinQuant AI RAG retrieval.")
    parser.add_argument(
        "--golden",
        type=Path,
        default=BACKEND / "evaluations" / "rag_golden_set.jsonl",
        help="Path to golden evaluation JSONL file.",
    )
    parser.add_argument("--top-k", type=int, default=5, help="Cutoff K for retrieval metrics.")
    parser.add_argument(
        "--strategy",
        choices=["all", "bm25", "tfidf", "hybrid"],
        default="all",
        help="Retrieval strategy to evaluate (default: all).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=BACKEND / "evaluations" / "reports",
        help="Directory for JSON and CSV evaluation reports.",
    )
    args = parser.parse_args()

    examples = load_golden_set(args.golden)
    service = FinancialRAGService(settings)
    strategies: list[RetrievalStrategy] = (
        ["bm25", "tfidf", "hybrid"] if args.strategy == "all" else [args.strategy]  # type: ignore[list-item]
    )

    try:
        golden_rel = args.golden.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        golden_rel = args.golden.name

    summaries: dict[str, dict] = {}
    all_rows: list[dict] = []
    for strat in strategies:
        summary, rows = _evaluate_strategy(service, examples, strategy=strat, k=args.top_k)
        summaries[strat] = summary
        all_rows.extend(rows)

    report = {
        "golden_set": golden_rel,
        "index_version": service.store.index_version,
        "chunk_count": len(service.store.chunks),
        "top_k": args.top_k,
        "mode": "extractive",
        "llm_used": False,
        "strategies": summaries,
        "note": (
            "All metrics are deterministically measured using local lexical retrieval "
            "(no LLM, no external APIs, no semantic embeddings). "
            "Citation precision verifies chunk ID traceability against retrieved passages."
        ),
        "results": all_rows,
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "rag_eval_report.json"
    csv_path = args.out_dir / "rag_eval_report.csv"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if all_rows:
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(all_rows[0].keys()))
            writer.writeheader()
            writer.writerows(all_rows)

    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))
    print(f"\nReports written to: {json_path.relative_to(ROOT)} and {csv_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
