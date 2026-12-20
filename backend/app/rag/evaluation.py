"""Deterministic retrieval evaluation metrics (zero LLM judge dependencies)."""

import json
import math
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class GoldenExample(BaseModel):
    id: str
    ticker: str
    question: str
    reference_answer: str
    relevant_chunk_ids: list[str] = Field(default_factory=list)
    expected_answerable: bool = True
    expected_source_evidence: str = ""
    category: str = "general"


def load_golden_set(path: Path) -> list[GoldenExample]:
    examples: list[GoldenExample] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        examples.append(GoldenExample.model_validate(json.loads(stripped)))
    return examples


def precision_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    if k <= 0:
        return 0.0
    top = retrieved_ids[:k]
    hits = sum(1 for cid in top if cid in relevant_ids)
    return hits / k


def recall_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    if not relevant_ids or k <= 0:
        return 0.0
    top = set(retrieved_ids[:k])
    hits = len(top & relevant_ids)
    return hits / len(relevant_ids)


def hit_rate_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    if not relevant_ids or k <= 0:
        return 0.0
    return 1.0 if any(cid in relevant_ids for cid in retrieved_ids[:k]) else 0.0


def mrr_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    if not relevant_ids or k <= 0:
        return 0.0
    for rank, cid in enumerate(retrieved_ids[:k], start=1):
        if cid in relevant_ids:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    if not relevant_ids or k <= 0:
        return 0.0
    dcg = 0.0
    for rank, cid in enumerate(retrieved_ids[:k], start=1):
        if cid in relevant_ids:
            dcg += 1.0 / math.log2(rank + 1)
    ideal_hits = min(len(relevant_ids), k)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return dcg / idcg if idcg > 0 else 0.0


def compute_retrieval_metrics(
    retrieved_ids: list[str],
    relevant_ids: list[str],
    k: int = 5,
) -> dict[str, float]:
    rel_set = set(relevant_ids)
    return {
        f"precision@{k}": round(precision_at_k(retrieved_ids, rel_set, k), 4),
        f"recall@{k}": round(recall_at_k(retrieved_ids, rel_set, k), 4),
        f"hit_rate@{k}": round(hit_rate_at_k(retrieved_ids, rel_set, k), 4),
        f"mrr@{k}": round(mrr_at_k(retrieved_ids, rel_set, k), 4),
        f"ndcg@{k}": round(ndcg_at_k(retrieved_ids, rel_set, k), 4),
    }


def aggregate_metrics(rows: list[dict[str, Any]], keys: list[str]) -> dict[str, float | None]:
    summary: dict[str, float | None] = {}
    for key in keys:
        values = [float(r[key]) for r in rows if r.get(key) is not None]
        summary[key] = round(sum(values) / len(values), 4) if values else None
    return summary


def citation_precision(cited_ids: list[str], retrieved_ids: list[str]) -> float | None:
    if not cited_ids:
        return None
    allowed = set(retrieved_ids)
    valid = sum(1 for cid in cited_ids if cid in allowed)
    return round(valid / len(cited_ids), 4)


def is_abstention_status(status: str) -> bool:
    return status in {"insufficient_evidence", "no_documents", "blocked"}
