"""Reproducible RAG evaluation runner producing JSON and CSV reports.

Computes deterministic retrieval metrics (Precision@K, Recall@K, Hit Rate@K, MRR@K, nDCG@K),
abstention accuracy, citation precision, latency statistics, and API error counts.
Optional RAGAS LLM-as-judge evaluation runs only when explicitly requested with credentials.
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
    run_ragas_optional,
)
from app.rag.schemas import RAGAskRequest  # noqa: E402
from app.rag.service import FinancialRAGService  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate FinQuant AI Financial RAG subsystem.")
    parser.add_argument(
        "--golden",
        type=Path,
        default=BACKEND / "evaluations" / "rag_golden_set.jsonl",
        help="Path to golden evaluation JSONL file.",
    )
    parser.add_argument("--top-k", type=int, default=5, help="Cutoff K for retrieval metrics.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=BACKEND / "evaluations" / "reports",
        help="Directory for JSON and CSV evaluation reports.",
    )
    parser.add_argument(
        "--include-ragas",
        action="store_true",
        help="Attempt optional RAGAS LLM-as-judge evaluation if installed and keyed.",
    )
    args = parser.parse_args()

    examples = load_golden_set(args.golden)
    service = FinancialRAGService(settings)
    k = args.top_k

    rows: list[dict] = []
    ragas_samples: list[dict] = []
    api_errors = 0
    retrieval_run = False

    for ex in examples:
        t0 = time.perf_counter()
        response = service.ask(RAGAskRequest(ticker=ex.ticker, question=ex.question, top_k=k))
        wall_ms = round((time.perf_counter() - t0) * 1000, 2)

        retrieved_ids = [ev.chunk_id for ev in response.evidence]
        cited_ids = [c.chunk_id for c in response.citations]

        can_score_retrieval = response.retrieval.embeddings_ready and bool(ex.relevant_chunk_ids)
        if response.status in {"unavailable"}:
            api_errors += 1

        row: dict = {
            "id": ex.id,
            "ticker": ex.ticker,
            "category": ex.category,
            "expected_answerable": ex.expected_answerable,
            "status": response.status,
            "abstained": is_abstention_status(response.status),
            "abstention_correct": (
                None
                if response.status in {"unconfigured", "unavailable"}
                else (is_abstention_status(response.status) == (not ex.expected_answerable))
            ),
            "retrieved_count": len(retrieved_ids),
            "cited_count": len(cited_ids),
            "citation_precision": citation_precision(cited_ids, retrieved_ids),
            "embedding_ms": response.latency.embedding_ms,
            "retrieval_ms": response.latency.retrieval_ms,
            "generation_ms": response.latency.generation_ms,
            "total_ms": response.latency.total_ms or wall_ms,
        }

        if can_score_retrieval and response.status not in {"unconfigured", "unavailable"}:
            retrieval_run = True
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
        if ex.expected_answerable and response.status == "answered":
            ragas_samples.append(
                {
                    "user_input": ex.question,
                    "response": response.answer,
                    "retrieved_contexts": [ev.excerpt for ev in response.evidence],
                    "reference": ex.reference_answer,
                }
            )

    metric_keys = [
        f"precision@{k}",
        f"recall@{k}",
        f"hit_rate@{k}",
        f"mrr@{k}",
        f"ndcg@{k}",
        "citation_precision",
        "embedding_ms",
        "retrieval_ms",
        "generation_ms",
        "total_ms",
    ]
    summary_metrics = aggregate_metrics(rows, metric_keys)
    abstention_evals = [
        r["abstention_correct"] for r in rows if r["abstention_correct"] is not None
    ]
    unanswerable_total = sum(1 for ex in examples if not ex.expected_answerable)
    answerable_total = sum(1 for ex in examples if ex.expected_answerable)
    retrieval_evaluated = sum(1 for r in rows if r.get(f"precision@{k}") is not None)
    citation_evaluated = sum(1 for r in rows if r.get("citation_precision") is not None)
    abstention_correct_count = sum(1 for x in abstention_evals if x)
    # Only report abstention accuracy over evaluated examples with explicit denominators
    abstention_accuracy = (
        round(abstention_correct_count / len(abstention_evals), 4) if abstention_evals else None
    )

    try:
        golden_rel = args.golden.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        golden_rel = args.golden.name

    ragas_result = (
        run_ragas_optional(ragas_samples, gemini_api_key=settings.gemini_api_key)
        if args.include_ragas
        else {
            "status": "not_requested",
            "note": "Pass --include-ragas to run optional LLM-as-judge evaluation.",
            "scores": None,
        }
    )

    report = {
        "golden_set": golden_rel,
        "examples_total": len(examples),
        "answerable_total": answerable_total,
        "unanswerable_total": unanswerable_total,
        "top_k": k,
        "gemini_configured": bool(settings.gemini_api_key),
        "embeddings_ready": service.store.embeddings_ready,
        "index_version": service.store.index_version,
        "retrieval_measured": retrieval_run,
        "retrieval_evaluated": f"{retrieval_evaluated}/{answerable_total}",
        "citation_evaluated": f"{citation_evaluated}/{answerable_total}",
        "abstention_evaluated": f"{len(abstention_evals)}/{len(examples)}",
        "abstention_unanswerable_coverage": (
            f"{sum(1 for r in rows if (not r['expected_answerable']) and r['abstention_correct'] is not None)}"
            f"/{unanswerable_total}"
        ),
        "abstention_accuracy": abstention_accuracy,
        "abstention_note": (
            "Abstention accuracy only reflects evaluated items (see abstention_evaluated "
            "and abstention_unanswerable_coverage); do not treat partial coverage as full-system accuracy."
        ),
        "api_errors": api_errors,
        "metrics": summary_metrics,
        "ragas": ragas_result,
        "note": (
            "Metrics are reported as null when not measured (e.g., missing GEMINI_API_KEY "
            "or unembedded index). Citation ID verification guarantees chunk traceability, "
            "not semantic entailment. LLM-as-judge scores are estimates and should be manually reviewed."
        ),
        "results": rows,
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "rag_eval_report.json"
    csv_path = args.out_dir / "rag_eval_report.csv"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if rows:
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))
    print(f"\nReports written to: {json_path} and {csv_path}")


if __name__ == "__main__":
    main()
