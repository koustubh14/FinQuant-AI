"""Build and persist the local CPU FAISS dense index for FinQuant AI RAG.

Example:
    uv run python backend/scripts/build_dense_index.py
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import settings  # noqa: E402
from app.rag.dense_store import FaissDenseStore  # noqa: E402
from app.rag.vector_store import FilingChunkStore  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Build local FAISS dense index (zero API cost).")
    parser.add_argument("--chunks", type=Path, default=settings.rag_index_path)
    parser.add_argument("--out-dir", type=Path, default=settings.rag_faiss_dir)
    parser.add_argument("--model", default=settings.rag_dense_model)
    args = parser.parse_args()

    chunk_store = FilingChunkStore(args.chunks)
    if not chunk_store.chunks:
        raise SystemExit(f"No chunks found at {args.chunks}")

    dense = FaissDenseStore(args.out_dir, model_name=args.model, device="cpu")
    manifest = dense.build_and_save(
        chunk_store.chunks,
        index_version=chunk_store.index_version or "unknown",
    )
    print(
        json.dumps(
            {
                "status": "ok",
                "index_dir": str(args.out_dir.relative_to(ROOT))
                if args.out_dir.resolve().is_relative_to(ROOT.resolve())
                else str(args.out_dir),
                "index_version": manifest["index_version"],
                "model_name": manifest["model_name"],
                "dimensions": manifest["dimensions"],
                "chunk_count": manifest["chunk_count"],
                "model_load_ms": manifest["model_load_ms"],
                "encode_ms": manifest["encode_ms"],
                "faiss_bytes": dense.index_file.stat().st_size,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
