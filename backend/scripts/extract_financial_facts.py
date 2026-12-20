"""Extract structured FinancialFacts from Phase 1 corpus into SQLite + committed JSON snapshot."""

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.financial.extractor import extract_all_facts  # noqa: E402
from app.financial.store import (  # noqa: E402
    DEFAULT_SNAPSHOT_PATH,
    DEFAULT_SQLITE_PATH,
    FinancialFactStore,
)


def main() -> None:
    facts = extract_all_facts()
    store = FinancialFactStore(sqlite_path=DEFAULT_SQLITE_PATH, snapshot_path=DEFAULT_SNAPSHOT_PATH)
    counts = store.upsert_facts(facts)
    snap = store.save_snapshot(facts)

    by_ticker = Counter(f.ticker for f in facts)
    by_stmt = Counter(f.statement_type for f in facts)
    by_std = Counter(f.accounting_standard for f in facts)
    print(f"Extracted total unique facts: {len(facts)}")
    print(f"SQLite upsert counts: {counts}")
    print(f"By ticker: {dict(sorted(by_ticker.items()))}")
    print(f"By statement type: {dict(sorted(by_stmt.items()))}")
    print(f"By accounting standard: {dict(sorted(by_std.items()))}")
    print(f"Snapshot written to: {snap}")


if __name__ == "__main__":
    main()
