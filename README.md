# FinQuant AI

An applied quantitative-finance research application combining market data,
statistical analysis, risk measures, chronological forecast evaluation and optional
AI interpretation. Python owns every numerical result and BUY/HOLD/SELL label;
Gemini supplies a separate, unverified explanation. This is a research portfolio
project, not a production trading system.

## Demo

**[Live application on Vercel](https://finquant-ai.vercel.app)** · [Deployment details and serverless limitations](docs/VERCEL_DEPLOYMENT.md)

![Real AAPL dashboard](docs/screenshots/aapl-dashboard.png)

- Adjusted-price returns, risk, distribution diagnostics and benchmark comparison.
- Three forecast candidates, validation-based selection and separate walk-forward holdout.
- Transparent recommendation votes and signal agreement, not invented probabilities.
- FastAPI, a React/TypeScript dashboard, SQLite snapshots and offline numerical replay.
- **63 backend tests and 3 frontend tests passed.** See the [deployment verification](docs/VERCEL_DEPLOYMENT.md) and [earlier verification report](docs/FINAL_VERIFICATION_REPORT.md).
- [GitHub Actions passed](https://github.com/koustubh14/FinQuant-AI/actions/runs/34941569637) for the initial published implementation, including backend checks and the frontend production build.

Vercel verification on September 16: **AAPL and RELIANCE.NS both succeed**.
Reliance's invalid benchmark is omitted with a warning. The earlier September 15
stock-data rejection remains documented as historical evidence; provider data can
change. Hosted saved runs are disabled; download the JSON before leaving the page.
[More screenshots and their provenance](docs/SCREENSHOT_GUIDE.md).

## What It Does

Enter a company or exchange-qualified ticker, choose history, forecast horizon and
risk-free-rate assumption. The dashboard displays the available daily price,
price/volume charts, realized risk, statistical diagnostics, forecast error
comparisons, decision evidence, optional news and methodology. Download the complete
JSON result or retrieve the immutable run ID.

## Architecture

```mermaid
flowchart LR
 UI[React / TypeScript] --> API[FastAPI / Pydantic]
 API --> O[Analysis orchestrator]
 O --> D[Yahoo data + validation]
 D --> Q[Returns / statistics / risk / benchmarks]
 D --> F[Naive / moving mean / Ridge]
 F --> E[Validation selection + holdout report]
 Q --> R[Deterministic Python rules]
 E --> R
 R --> AI[Optional Gemini narrative]
 O --> DB[(SQLite snapshots)]
 API --> UI
```

[Architecture and data-flow diagrams](docs/ARCHITECTURE_DIAGRAMS.md) ·
[Reference project lessons](docs/REFERENCE_PROJECT_ANALYSIS.md) ·
[Evidence manifest](EVIDENCE.md)

## Analysis Pipeline

Company/ticker → resolution → OHLCV/metadata → quality validation → adjusted returns,
statistics and risk → optional aligned benchmark → full-horizon forecast evaluation
→ Python recommendation → optional AI interpretation → typed API result, saved
snapshot and dashboard. Optional benchmark/news/AI failures are disclosed separately.

## Quantitative Methods

Simple and log returns; cumulative and geometric annual return; sample annual
volatility; 20-session moving mean, return and volatility; mean, median, sample
variance, skewness, excess kurtosis, quantiles and lag-one correlation.
Shapiro–Wilk is an assumption diagnostic, not proof of predictability.
[Formulas, inputs, assumptions and edge cases](docs/QUANTITATIVE_METHODOLOGY.md).

## Risk Analytics

Sharpe, Sortino, downside deviation, maximum drawdown, one-session historical 95%
VaR and empirical expected shortfall. Gaussian VaR is explicitly an assumption-based
comparator. Annualization uses 252 observed sessions. Undefined ratios appear as
unavailable, not zero. Beta and correlation use matching return endpoints.
Default benchmarks are price indices, so relative return is not alpha.

## Forecasting and Validation

Naive last price, trailing-20 mean, and Ridge on five lagged log returns are evaluated
on chronological, non-overlapping full-horizon folds. Earlier folds select minimum
RMSE; later folds assess the locked model identity. Training-only scaling and a
holdout-perturbation test guard against using future observations prematurely.

In the measured AAPL run, naive wins validation while Ridge later has lower
holdout error. The selected model stays naive. Prediction intervals are not shown
because coverage has not been calibrated.
[Full forecasting methodology](docs/FORECASTING_METHODOLOGY.md).

## Recommendation Engine

Equal-weight trend, momentum, risk, forecast and available benchmark votes form a
score. BUY at ≥0.4, SELL at ≤-0.4, otherwise HOLD; stale data forces HOLD.
Agreement means the fraction of available votes matching the action, **not** a
probability of correctness. Rules are explicit, heuristic and not backtested.
[Signal definitions](docs/RECOMMENDATION_METHODOLOGY.md).

## AI Interpretation

The default request makes no LLM call. With `include_ai=true` and a configured key,
one bounded Gemini REST request explains structured data. Missing credentials,
HTTP errors and network failure preserve numerical output. Live authenticated
generation was not verified because no key was configured. Successful and failed
response handling are tested with mocked HTTP responses; narrative accuracy is
not guaranteed and it cannot overwrite structured fields.

## Data Quality

Invalid prices, partial/interior null rows, duplicate or unordered dates and
insufficient history are rejected. Only one all-null OHLC/adjusted-close trailing
row with zero volume can be excluded, with its date and reason recorded.
Timestamp validity is checked before exclusion. No forward filling.

Absent weekdays are reported without claiming they are missing exchange sessions.
Invalid NIFTY history disables the benchmark, not stock analytics. The latest
Reliance live request fails because its formerly trailing null row is now interior.
This is an intentional data-quality boundary.

## API

| Method | Route | Purpose |
| --- | --- | --- |
| GET | /api/health | Version and AI configuration status |
| POST | /api/analyze | Structured quantitative result |
| GET | /api/analysis/{uuid} | Saved run, including input history and provenance |
| GET | /api/models | Implemented candidate definitions |
| GET | /api/methodology | Calculation conventions |

OpenAPI: [local interactive documentation](http://127.0.0.1:8000/docs).
Example body:

```json
{"symbol":"AAPL","period":"2y","forecast_horizon":30,"annual_risk_free":0,"include_ai":false}
```

PowerShell request after starting the backend:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/analyze -Method Post -ContentType application/json -Body '{"symbol":"AAPL","period":"2y","forecast_horizon":30}'
```

Responses have `company`, `quality`, `returns`, `risk`, `statistics`, `benchmark`,
`forecast`, `recommendation`, `history`, `news`, `interpretation` and `provenance`.
Domain errors use `error.code`/`error.message`; malformed request bodies use
FastAPI's standard 422 validation detail. Provider unavailability returns 503.

## Technology

Python, FastAPI, Pydantic, pandas, NumPy, SciPy, scikit-learn, yfinance, httpx and
SQLite; React, TypeScript, Vite and Recharts; pytest, Ruff and Vitest.
Dependencies are resolved in `uv.lock` and `frontend/package-lock.json`.
No agents framework, RAG or trading-execution stack is required.

## Project Structure

| Directory | Purpose |
| --- | --- |
| backend/app/data | Ticker resolution, provider boundary, validation |
| backend/app/analytics and risk | Independently testable statistical functions |
| backend/app/forecasting | Models, error metrics and temporal evaluation |
| backend/app/recommendation and ai | Separate rules and optional interpretation |
| backend/app/services and schemas | Orchestration, storage and contracts |
| backend/tests | Numerical, leakage, data, provider and API tests |
| frontend/src | Typed dashboard, charts, formatters and API client |
| scripts | Live verification, replay, profiling, secret scan and screenshots |
| docs | Methods, evidence, reports and interview material |

## Running Locally

Verified with **Python 3.14.0**, **Node 24.18.0** and npm. Install
[uv](https://docs.astral.sh/uv/getting-started/installation/) or use an existing
Python environment. The declared Python range is 3.12–3.14; only 3.14 was tested
here. Use two terminals from the cloned project directory.

Backend, PowerShell:

```powershell
uv sync --frozen --python 3.14
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Frontend, second terminal:

```powershell
cd frontend
npm ci --ignore-scripts
npm run dev
```

Open [the dashboard](http://127.0.0.1:5173).
On Linux/macOS, use `.venv/bin/python` in place of the Windows executable path.
The quantitative app requires public market-data access but no paid API key.
No synthetic fallback is served as live data.

Optionally copy `.env.example` to `.env`. All entries in the example are blank.
`GEMINI_API_KEY` enables optional AI; `GEMINI_MODEL` defaults to
`gemini-2.5-flash`. `FINQUANT_DATA_DIR` defaults to project-root `data/`;
`FINQUANT_CORS_ORIGINS` defaults to localhost/127.0.0.1 port 5173.
Never commit `.env`, downloaded data or the local database.

Docker: `docker compose up --build`, then port 8080.
**Configuration prepared; runtime not verified in the current environment.**
The Docker engine is unavailable. GitHub Actions passed both initial jobs. The
application is now deployed to Vercel; see [configuration, environment variables
and verification](docs/VERCEL_DEPLOYMENT.md).

## Tests

From the project root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check backend scripts
.\.venv\Scripts\ruff.exe format --check backend scripts
.\.venv\Scripts\python.exe scripts/security_check.py
cd frontend
npm test
npm run build
```

Tests use clearly synthetic fixtures, without external APIs. They include known
numerical answers, malformed histories, empty datasets, provider retries/cache
isolation, recommendation rules, API snapshots, and optional AI failure handling.
Two dependency deprecation warnings remain in the Python test client.

With the backend running, `python scripts/verify_live.py` records real provider
outcomes under `docs/results/` and successful complete snapshots under ignored
`data/examples/`. Use the virtual-environment Python.

```powershell
.\.venv\Scripts\python.exe scripts/replay.py data/examples/AAPL.json
```

Replay checks the input fingerprint and recomputes returns, risk, statistics,
forecasts and recommendations without network access. It reuses saved benchmark
relative-return context; it does not independently replay benchmark covariance.
Raw snapshots are kept locally, not distributed as a licensed market dataset.

## Example Results

| Recorded run | Data end | Annual return | Annual volatility | Max drawdown | Selected model |
| --- | --- | ---: | ---: | ---: | --- |
| AAPL, 2026-09-15 UTC | 2026-09-14 | 24.88% | 28.97% | -33.36% | naive |
| RELIANCE.NS, 2026-09-14 UTC (saved earlier run) | 2026-09-11 | -7.25% | 20.76% | -23.87% | naive |

These are two distinct recorded runs, not simultaneous current quotes.
AAPL latest results: [live verification JSON](docs/results/live_verification.json).
Reliance's earlier successful result:
[initial verification JSON](docs/results/initial_live_verification.json).
The latest Reliance request returns 422 for an interior null row.

| Model | Validation RMSE | Holdout MAE | Holdout RMSE |
| --- | ---: | ---: | ---: |
| naive | 12.580 | 14.190 | 17.411 |
| moving_average | 16.302 | 15.175 | 18.917 |
| ridge_lags | 14.730 | 13.505 | 16.643 |

AAPL errors above are adjusted USD price units. Naive remains selected from
validation even though Ridge performs better on this later holdout.
These results do not measure trading profitability or recommendation accuracy.

## Limitations

Public data can be delayed, revised, incomplete or unavailable. No full exchange
calendar, historical risk-free curve, point-in-time fundamentals, FX conversion,
calibrated forecast interval, strategy backtest, transaction costs, authentication
or production monitoring is included. SQLite is for local research, with no
retention policy yet. See [technical report](docs/TECHNICAL_REPORT.md) and
[honest scorecard](docs/PROJECT_SCORECARD.md).

## Financial RAG Assistant (₹0 Zero-Cost Hybrid + Local Neural Reranking)

A separate RAG subsystem (`backend/app/rag/`) answers research questions over
official SEC EDGAR filings with **₹0 recurring inference cost**. Hosted LLM calls
(SiliconFlow `Qwen/Qwen3-8B`) are **strictly disabled by default**
(`FINQUANT_RAG_ENABLE_LLM=false`, `FINQUANT_SILICONFLOW_VERIFIED_FREE=false`) and
never invoked unless explicitly verified free. Quantitative Python calculations
and `BUY/HOLD/SELL` recommendations are never modified.

```mermaid
flowchart LR
  EDGAR[SEC EDGAR AAPL FY2026 10-K] --> LOAD[HTML / PDF Loader]
  LOAD --> CHUNK[Section-Aware Chunker<br/>Tables Preserved]
  CHUNK --> BUNDLE[rag_index.json<br/>50 chunks, 129 KB]
  CHUNK --> FAISS[Persisted Local FAISS Index<br/>BAAI/bge-small-en-v1.5, 384-dim, 77 KB]
  Q[User Question + Ticker + FY] --> GUARD[Safety & Temporal Guards]
  GUARD --> FILTER[Pre-Retrieval Metadata Filter<br/>ticker / fiscal_year / doc_type]
  FILTER --> RET[BM25 + TF-IDF + FAISS Dense]
  BUNDLE --> RET
  FAISS --> RET
  RET --> RRF[Reciprocal Rank Fusion<br/>k=60]
  RRF --> MMR[Optional MMR Diversity]
  RRF --> CE[Local CrossEncoder Reranker<br/>ms-marco-MiniLM-L-6-v2]
  CE --> EXT[Verbatim Extractive Answerer<br/>Parent-Child Context + Conflict Check]
  EXT --> VER[Citation ID Verification]
  VER --> API[POST /api/rag/ask]
  API --> UI[Ask Financial Research Panel]
```

### Zero-Cost Hardware & Model Profile (Windows 11, 16 GB RAM, CPU / Intel Iris Xe)

| Component | Model / Method | Size / Footprint | Recurring Cost |
| --- | --- | --- | --- |
| Dense embeddings | `BAAI/bge-small-en-v1.5` (CPU, L2-normalized) | ~133 MB model, `76.8 KB` FAISS index (`384`-dim) | **₹0** |
| Neural reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` (CPU) | ~90 MB model | **₹0** |
| Sparse retrieval | Okapi BM25 + `scikit-learn` TF-IDF (1–2 n-grams) | Built-in | **₹0** |
| Answer mode (default) | Verbatim extractive + parent-child expansion + conflict check | Built-in | **₹0** |
| Hosted LLM (optional) | SiliconFlow `Qwen/Qwen3-8B` | Disabled by default | Requires explicit `FINQUANT_SILICONFLOW_VERIFIED_FREE=true` |

One-time measured local CPU load times (`backend/evaluations/reports/rag_eval_report.json`):
- `BAAI/bge-small-en-v1.5` load: **`5,775 ms`** (encode 50 chunks once: **`8,078 ms`**)
- `cross-encoder/ms-marco-MiniLM-L-6-v2` load: **`15,140 ms`**

### Measured 7-Strategy Benchmark (24-Item Golden Set, K=5, Real Local CPU Execution)

Evaluated on `backend/evaluations/rag_golden_set.jsonl` (18 answerable AAPL items +
6 unanswerable/cross-company/prompt-injection items). Recurring inference cost: **₹0**.

| Strategy | Dense Backend | Reranker Mode | P@5 | R@5 | Hit Rate@5 | MRR@5 | nDCG@5 | Citation Prec. | Abstention | Avg Total ms |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| **BM25** | `unavailable` | `none` | `0.2333` | `0.7037` | `0.8333` | `0.6806` | `0.6148` | `1.0000` | `6/6` | `23.06` |
| **TF-IDF** | `unavailable` | `none` | `0.2000` | `0.6018` | `0.7778` | `0.6500` | `0.5566` | `1.0000` | `6/6` | `22.87` |
| **Dense (FAISS)** | `faiss:BAAI/bge-small-en-v1.5` | `none` | `0.2333` | `0.6852` | `0.8333` | `0.6083` | `0.5667` | `1.0000` | `6/6` | `52.06` |
| **Hybrid (Weighted)** | `unavailable` | `none` | `0.2333` | `0.7037` | `0.8333` | `0.6667` | `0.6145` | `1.0000` | `6/6` | `22.38` |
| **RRF (Sparse+Dense)** | `faiss:BAAI/bge-small-en-v1.5` | `none` | `0.2667` | `0.7407` | `0.8889` | `0.6870` | `0.6433` | `1.0000` | `6/6` | `47.17` |
| **RRF + MMR** | `faiss:BAAI/bge-small-en-v1.5` | `none` | `0.2444` | `0.7037` | `0.8889` | `0.6685` | `0.6094` | `1.0000` | `6/6` | `46.84` |
| **RRF + Neural Rerank** | `faiss:BAAI/bge-small-en-v1.5` | **`neural-cross-encoder:cross-encoder/ms-marco-MiniLM-L-6-v2`** | **`0.2889`** | **`0.8241`** | **`0.9444`** | **`0.7426`** | **`0.7155`** | `1.0000` | `6/6` | `1433.20` |

### Local Commands

```powershell
# Install CPU-only dense/reranker packages (excluded from Vercel runtime)
uv sync --frozen --group dense

# Build & persist local FAISS index (data/faiss_index/)
uv run python backend/scripts/build_dense_index.py

# Benchmark all 7 retrieval strategies
uv run python backend/scripts/evaluate_rag.py --strategy all
```

### Vercel vs. Local Runtime

- **Local (`uv sync --group dense`):** Full BM25 + TF-IDF + FAISS (`BAAI/bge-small-en-v1.5`) + RRF + CrossEncoder (`ms-marco-MiniLM-L-6-v2`) at **₹0** recurring cost.
- **Vercel serverless (slim `backend/requirements.txt`):** Runs zero-cost BM25 + TF-IDF + RRF + MMR + explicitly labeled `lexical-overlap-reranker` (no torch/CUDA/FAISS bloat inside the serverless bundle).

### Limitations & Honesty Notes

- **Generation metrics:** `faithfulness` and `answer_relevance` are honestly reported as **`null` (`disabled_zero_cost_compliance`)** because hosted LLM generation is disabled by default.
- **SiliconFlow verification:** `BAAI/bge-m3` and `BAAI/bge-reranker-v2-m3` do not exist on `api.siliconflow.com/v1` (`HTTP 400`), and `Qwen/Qwen3-8B` is rate-limited (`HTTP 429`) and not verified permanently free.
- **Citation ID verification:** Guarantees traceability to retrieved chunk IDs, not independent semantic entailment of an interpretation.
- **Single bundled filing:** Only Apple (`AAPL`) FY2026 Form 10-K (50 chunks) is bundled; `MSFT`/`NVDA` queries intentionally return `no_documents`.

## Phase 1: India-First Financial Evidence Intelligence

In addition to the quantitative research dashboard and the Apple FY2026 10-K Q&A
subsystem, `backend/app/research/` introduces a **₹0 recurring-cost** India-first
filing research foundation around five NSE/BSE pilot issuers:

| NSE Symbol | Legal Issuer | BSE / ISIN | Corporate Action Lineage | Corpus Status (Phase 1.2) |
| --- | --- | --- | --- | --- |
| `RELIANCE` | Reliance Industries Limited | `500325` / `INE002A01018` | Jio Financial demerger (2023-07-20) | **6/6 Extracted** — 2 ARs + 4 QRs (`447/447` pages, `1,861` chunks) |
| `TATAMOTORS_LEGACY` | Tata Motors Limited (pre-demerger combined) | `500570` / `INE155A01022` | Valid through **2025-09-30** | **3/3 Extracted** — 80th AR + Q4 FY25 + Q1 FY26 (`1,453` chunks) |
| `TMPV` | Tata Motors Passenger Vehicles Limited | `500570` / `INE155A01022` | PV/EV/JLR effective **2025-10-01** | **4/7 Extracted** — 81st AR + Q2 FY27 PDF + Q1 FY27 Cons. PDF + Q4 FY26 PR (`1,453` chunks) |
| `TMCV` | Tata Motors Limited (Commercial Vehicles) | `544569` / `INE1TAE01010` | Demerged **2025-10-01**; renamed **2025-10-29** | **3/5 Extracted** — Q2 FY27 Cons. + Q3 FY26 SA + Q4 FY26 PR (`54` chunks); 2 iXBRL `inaccessible` |
| `HDFCBANK` | HDFC Bank Limited | `500180` / `INE040A01034` | HDFC Ltd amalgamation (2023-07-01) | **2/8 Extracted** — FY25 & FY26 audited **SEC Form 20-F** (`160` chunks); India ARs/QRs in manual manifest |
| `INFY` | Infosys Limited | `500209` / `INE009A01021` | — | **2/8 Extracted** — FY25 & FY26 audited **SEC Form 20-F** (`160` chunks); India ARs/QRs in manual manifest |
| `TCS` | Tata Consultancy Services Limited | `532540` / `INE467B01029` | Not US-listed (no SEC 20-F) | **0/6** — NSE Archive/`tcs.com` blocked; listed in `manual_download_manifest.json` |

**Totals (`backend/app/research/data/index_manifest.json`):** `43` manifest documents → **`20` extracted** (**`5,141` chunks**, **`5,141` persisted FAISS 384-dim vectors**, **`6/7` canonical issuers live**), **`9` inaccessible** (respecting `HTTP 403` / `ReadTimeout` / `WinError 10054`), **`14` pending manual URL**.
See `backend/app/research/data/manual_download_manifest.json` for exact official URLs, expected filenames, and one-line `--local-pdf` ingestion commands for all remaining `23` blocked/pending India-GAAP filings (including iXBRL HTML extraction via `bs4-ixbrl-v2` preserving context, period, entity, unit, scale, and sign).

### Phase 1 API Endpoints (`/api/research/*`)

- `GET /api/research/companies` · `GET /api/research/companies/{ticker}`
- `GET /api/research/documents` (paginated, filterable) · `GET /api/research/documents/{document_id}` · `GET /api/research/documents/{document_id}/sections`
- `GET /api/research/chunks/{chunk_id}`
- `GET /api/research/status` (corpus freshness, index manifest, failures)
- `POST /api/research/search` (single-company, multi-year, consolidated/standalone, explicit `peer_tickers`, full SHA-256 lineage, zero LLM)

### Local Phase 1 Commands

```powershell
# Install CPU-only dense + PDF dependencies (never bundled into Vercel)
uv sync --frozen --group dense --group pdf

# Full-document ingestion (0 = no page or chunk truncation) and FAISS index build
uv run python backend/scripts/ingest_india_corpus.py --max-pages 0 --max-chunks-per-doc 0 --build-faiss

# Manually ingest a downloaded official PDF for a blocked issuer (e.g., TCS)
uv run python backend/scripts/ingest_india_corpus.py --document-id TCS-AR-FY2025-26 --local-pdf path\to\tcs-ar-2025-26.pdf --build-faiss

# Evaluate the 36-case draft India golden set
uv run python backend/scripts/evaluate_india_research.py
```

### Phase 1 Evaluation Status (`backend/evaluations/reports/india_phase1_eval_report.json`)

- **36 draft evaluation cases** (`0/36` human-verified → `Precision@K`, `Recall@K`, `Hit Rate@K`, `MRR@K`, `nDCG@K` honestly reported as **`null`** until human review).
- **Cross-company leakage:** `0/36`
- **Cross-period leakage:** `0/36`
- **Citation traceability:** `90/90` (100% traced to real indexed chunks & documents)
- **Corpus:** `12` extracted official PDFs (`4,764` chunks), `6` HTTP 403 `inaccessible`, `12` quarterly slots `pending_manual_url`, persisted local FAISS (`BAAI/bge-small-en-v1.5`, `384`-dim) + local neural CrossEncoder (`cross-encoder/ms-marco-MiniLM-L-6-v2`).
- **Known gap:** `HDFCBANK`, `TCS`, and `INFY` require manual browser download and `--local-pdf` ingestion due to `HTTP 403` access controls. Phase 1 is **not yet complete** for those three issuers.

## Phase 2: Financial Intelligence & Deterministic Claim Verification

Built on top of Phase 1 (`backend/app/financial/`), Phase 2 converts real filing
disclosures into normalized, traceable **`Decimal`** financial facts and provides
a **deterministic, zero-LLM** computation and claim-verification engine
(`llm_used = false`, **₹0 recurring cost**).

### Architecture & Modules

- **`schemas.py`** — Typed `FinancialFact` (30+ provenance, normalization, basis, accounting standard, audit, and restatement fields using exact `Decimal`), `ComputedMetric`, `ClaimVerifyResponse`, `StatementResponse`, `CoverageResponse`.
- **`taxonomy.py`** — Income Statement (11), Balance Sheet (9), Cash Flow (5), and a **separate Banking metric family** (`interest_income`, `interest_expense`, `net_interest_income`, `provisions_credit_losses`, `net_interest_margin`, `gross_npa`, `net_npa`, `capital_adequacy_ratio`, `tier1_capital_ratio`, `casa_ratio`, `advances`, `deposits`).
- **`normalizer.py`** — Indian/international `Decimal` parser, exact scale factors (`unit`, `thousand`, `lakh`, `million`, `crore`, `billion`), and strict `check_comparability()` guards (entity/corporate-action lineage, consolidated/standalone, currency, instant/duration, granularity, accounting standard).
- **`extractor.py`** — Programmatic parser over indexed `corpus_index.json` chunks (zero hardcoded numbers). Fixes two real data-integrity bugs caught during audit:
  1. `INFY` Form 20-F `tbl8` is verified as **USD millions** (overriding Phase 1's mislabeled `rs in millions` caption).
  2. `HDFCBANK` Form 20-F `tbl17` splits strictly after the first `|` so footnote references like `(7)`, `(10)`, `(11)` are never parsed as values (`FY2025-26` CAR=`19.71%`, Tier I=`17.73%`, NIM=`3.6%`, Gross NPA=`1.2%`).
- **`formulas.py`** — Exact `Decimal` formulas (`v1.0.0`): `revenue_growth`, `pat_growth`, `operating_margin`, `net_profit_margin`, `debt_to_equity`, `current_ratio`, `free_cash_flow` (`CFO - |CapEx|`), `debt_growth`, `nii_growth`, `deposits_growth`, `advances_growth`, with zero/negative denominator guards and full `input_fact_ids` + citation lineage.
- **`claims.py`** — Deterministic template-based claim verifier returning `SUPPORTED`, `CONTRADICTED`, `PARTIALLY_SUPPORTED`, `INSUFFICIENT_EVIDENCE`, `NOT_COMPARABLE`, or `INVALID_CLAIM` with explicit tolerances (`±0.5 pp`). Missing evidence is never marked `CONTRADICTED`.
- **`store.py`** — Persistent SQLite store (`data/financial_facts.sqlite3`, gitignored) + committed portable snapshot (`backend/app/financial/data/facts_snapshot.json`) with SHA-256 deduplication, restatement versioning, and `fact_audit_history`.

### Actual Extracted Corpus (`backend/app/financial/data/facts_snapshot.json`)

**168 unique traceable facts** (`94` IndAS, `66` SEC Form 20-F US GAAP, `8` SEC Form 20-F IFRS):

| Issuer | Facts | Statement Breakdown / Basis | Known Gaps |
| --- | ---: | --- | --- |
| `HDFCBANK` | **66** | Banking (`30`), Balance Sheet (`18`), Income Statement (`18`) — SEC Form 20-F US GAAP (`FY2023-24`–`FY2025-26`) | Net NPA % & CASA ratio not tabulated in summary table; Indian RBI filings pending manual download |
| `RELIANCE` | **56** | Consolidated IndAS P&L/BS/CF (`FY2024-25`–`FY2025-26`), Standalone BS, Q1/Q2 FY27 | — |
| `TATAMOTORS_LEGACY` | **16** | Pre-demerger Consolidated & Standalone P&L (`FY2023-24`–`FY2024-25`) | Valid only through `2025-09-30`; never merged with `TMPV`/`TMCV` |
| `TMPV` | **15** | Post-demerger Standalone P&L, Consolidated Operating CF (81st AR), Q2 FY27 Standalone | FY25 CF includes CV undertaking; FY26 includes CV only Q1 |
| `INFY` | **8** | Consolidated SEC Form 20-F IFRS (`FY2024-25`–`FY2025-26`, **USD millions**) | Full BS/CF tables pending deeper 20-F extraction / manual India AR |
| `TMCV` | **7** | Q2 FY27 Consolidated & Q3 FY26 Standalone (`IndAS`, `₹ crore`) | Full annual report not yet indexed |
| `TCS` | **0** | `coverage_level = none` | Not US-listed; NSE/`tcs.com` blocked automated access |

### Phase 2 API Endpoints

- `GET /api/financial/facts/{ticker}`
- `GET /api/financial/statements/{ticker}`
- `GET /api/financial/metrics/{ticker}`
- `POST /api/financial/compare`
- `POST /api/financial/calculate`
- `POST /api/claims/verify`
- `GET /api/financial/coverage/{ticker}`

### Phase 2 Draft Evaluation (`backend/evaluations/reports/phase2_eval_report.json`)

- **90 draft structured financial facts** (`human_verified = 0`) in `backend/evaluations/financial_facts_draft.jsonl`.
- **54 draft claim-verification cases** (`human_verified = 0`) in `backend/evaluations/claim_verification_draft.jsonl`.
- **Draft self-consistency (NOT human-verified ground truth):** `54/54` (`ground_truth_accuracy_reported = null`), abstention/guard consistency `11/11`, claims with citations `45/54` (remaining 9 are unindexed/invalid claims), total runtime `29.07 ms` (`0.538 ms/claim`).

### Local Phase 2 Commands

```powershell
# Extract structured facts from Phase 1 corpus into SQLite + JSON snapshot
uv run python backend/scripts/extract_financial_facts.py

# Generate draft evaluation JSONL files and run deterministic claim benchmark
uv run python backend/scripts/evaluate_phase2.py
```

### Frontend Workspace

Added **`FinancialIntelligenceWorkspace.tsx`** (`#financial-intelligence`) with four tabs:
**A. Financial Statements**, **B. Metric Analysis**, **C. Claim Verification**, and **D. Evidence & Audit Trail** — clearly distinguishing extracted facts, normalized facts, calculated metrics, user claims, and unavailable data. Existing quantitative dashboard, `BUY/HOLD/SELL` logic, `/api/analyze`, `/api/rag/*`, and `/api/research/*` remain untouched.

### Phase 2.1: Financial Data Validation & Accounting Integrity

- **Expanded Corpus (`208` unique traceable facts, up from `168`):**
  - `RELIANCE`: **`76`** facts (added Standalone P&L p.59 & Standalone CF p.61 alongside Consolidated P&L/BS/CF + Q1/Q2 FY27).
  - `INFY`: **`28`** facts (extracted full audited IFRS USD Consolidated Balance Sheet & Cash Flow Statement from official SEC Form 20-F HTML; `A = L + E` and `CFO + CFI + CFF = Net Change` reconcile exactly).
  - `HDFCBANK`: **`66`** facts (added `credit_to_deposit_ratio = 99.97%` for `FY2025-26`; `Net NPA %` and `CASA ratio` explicitly reported missing — never inferred).
- **Immutable Human Fact Review Workflow:**
  - `GET /api/financial/review/queue` · `POST /api/financial/facts/{fact_id}/review` · `GET /api/financial/facts/{fact_id}/reviews` · `GET /api/financial/audit`
  - SQLite table `fact_human_reviews` stores `confirm`, `reject`, `correct_value`, `correct_metric`, `flag_ambiguous_unit`, and `flag_incorrect_period` overlays **without ever overwriting original extracted `raw_value`**.
  - Added **Tab E (`Human Fact Review`)** and **Tab F (`Coverage Dashboard`)** to `FinancialIntelligenceWorkspace.tsx`.
- **Banking Formula Separation & Strict Comparability:**
  - Separate `BANKING_ONLY_FORMULAS` and `INDUSTRIAL_ONLY_FORMULAS` registries; unsuitable ratios return explicit `NOT_APPLICABLE` (`debt_to_equity` on `HDFCBANK`, `credit_to_deposit_ratio` on `RELIANCE`).
  - Strict cross-standard guard refuses silent mixing of `IndAS`, `SEC_20F_US_GAAP`, `SEC_20F_IFRS`, `US_GAAP`, and `IFRS` without explicit conversion rules.
  - Coverage dashboard withholds `overall_quality_score` (`null`) whenever essential metrics are missing or facts are not yet human-verified.
- **Metric-Specific Claim Tolerances:** `±0.5 pp` (growth), `±0.3 pp` (margins), `±0.1 pp` (banking ratios), `±0.2 pp` (`credit_to_deposit_ratio` / `casa_ratio`), `±0.05x` (multiples).
- **Phase 2.1 Validation Report (`backend/evaluations/reports/phase2_1_eval_report.json`):**
  - `60/60` source-text string checks (`review_status = "agent_source_checked"`, **`human_verified = 0`** — AI checks are never labeled human-verified ground truth).
  - `7/7` accounting identity reconciliations passed (`RELIANCE` & `INFY` `A = L + E`, `RELIANCE` total debt `= 374,421`, `INFY` CF net change).
  - `32/32` independent `Decimal` formula checks matched exactly.
  - `32/32` hardened claim-verification checks across all 6 verdicts (`SUPPORTED`, `CONTRADICTED`, `PARTIALLY_SUPPORTED`, `INSUFFICIENT_EVIDENCE`, `NOT_COMPARABLE`, `INVALID_CLAIM`).

## Phase 3: Forecast Integrity & Honest Statistical Validation

Built as a separate, CPU-only, **₹0 recurring-cost** subsystem under
`backend/app/forecast_integrity/` (zero LLM calls, zero heavyweight deep-learning
frameworks). Existing `/api/analyze`, `BUY/HOLD/SELL` logic, `/api/rag/*`,
`/api/research/*`, and `/api/financial/*` remain untouched.

### Architecture & Statistical Rigor

- **Separate Forecast Targets:** `adjusted_price` (level), `log_return`, and `volatility` (20-session annualized realized volatility). Fundamental forecasts are strictly excluded.
- **Horizons:** `1`, `5`, `20`, and `60` **trading days** (never conflated with calendar days).
- **Point-in-Time Market Data Validation (`data_quality.py`):** Rejects duplicate timestamps, non-positive prices, future timestamps, and missing/NaN observations (no silent forward-fill); flags extreme jumps (`|log return| > 0.35`), large gaps (`≥5` business days), and stale series; records SHA-256 provenance.
- **Baselines (`BASELINE_MODELS`):** `naive_random_walk`, `historical_mean`, `drift`, `seasonal_naive` (only when periodicity is justified), `hist_vol_baseline`.
- **Candidate Models (`CANDIDATE_MODELS`):** `ar_bic` (AutoReg AR(p), train-only BIC), `arima_p10` (differenced ARIMA(p,1,0)), `ets_ses` (SciPy-optimized SES), `ets_holt` (Holt Linear Trend), `ridge_lags` (train-only scaler + Ridge(α=10)), `ewma_vol` (RiskMetrics λ=0.94).
- **Walk-Forward Validation (`engine.py`):** `expanding`, `rolling`, and untouched chronological `holdout`. Strict zero-look-ahead: models, scalers, hyperparameters, residual intervals, and point-in-time market regimes (`high_vol`, `low_vol`, `rising`, `falling`, `sideways`) see only `[:origin]`.
- **Metrics & Comparison (`metrics.py`, `diagnostics.py`):**
  - Price: `MAE`, `RMSE`, `sMAPE`, `MASE`, `bias` · Return: `MAE`, `RMSE`, `directional_accuracy`, `mean_error`, baseline-relative improvement · Volatility: `MAE`, `RMSE`, `QLIKE` · Intervals: 80%/95% empirical coverage, width, Gneiting-Raftery Interval Score.
  - **Diebold-Mariano test** with Newey-West/Bartlett HAC long-run variance for overlapping multi-step horizons + Harvey-Leybourne-Newbold (1997) finite-sample adjustment + **Holm-Bonferroni** multiple-comparison correction.
  - Diagnostics: ACF (lags 1–10), **Ljung-Box Q-test**, **Engle ARCH-LM heteroskedasticity**, **Variance Ratio VR(2)**, **CUSUM structural break**, lag-1 error persistence.
  - Explicit trust statuses: `BASELINE_ONLY`, `OUTPERFORMS_BASELINE`, `NO_DEMONSTRATED_EDGE`, `INSUFFICIENT_DATA`, `VALIDATION_FAILED`.

### Actual Live NSE Benchmark (`backend/evaluations/reports/phase3_eval_report.json`)

24 chronological expanding-window origins per instrument/target/horizon (`15.03s` total, ₹0 Yahoo Finance):

| Instrument | Obs (Dates) | Price `h=1, 5, 20` | Log Return `h=5` | Volatility `h=5` | Naive `h=5` Price RMSE / 95% PI Cov |
| --- | --- | --- | --- | --- | --- |
| `RELIANCE.NS` | `496` (`2024-12-18..2026-12-18`) | **`NO_DEMONSTRATED_EDGE`** (3/3) | `NO_DEMONSTRATED_EDGE` | `OUTPERFORMS_BASELINE` | `42.08` / `91.7%` |
| `HDFCBANK.NS` | `496` (`2024-12-18..2026-12-18`) | **`NO_DEMONSTRATED_EDGE`** (3/3) | `NO_DEMONSTRATED_EDGE` | `NO_DEMONSTRATED_EDGE` | `16.15` / `95.8%` |
| `INFY.NS` | `496` (`2024-12-18..2026-12-18`) | **`NO_DEMONSTRATED_EDGE`** (3/3) | `NO_DEMONSTRATED_EDGE` | `OUTPERFORMS_BASELINE` | `56.78` / `91.7%` |
| `TCS.NS` | `496` (`2024-12-18..2026-12-18`) | **`NO_DEMONSTRATED_EDGE`** (3/3) | `NO_DEMONSTRATED_EDGE` | `OUTPERFORMS_BASELINE` | `103.01` / `91.7%` |
| `TMPV.NS`\* | `496` (`2024-12-18..2026-12-18`) | **`NO_DEMONSTRATED_EDGE`** (3/3) | `NO_DEMONSTRATED_EDGE` | `NO_DEMONSTRATED_EDGE` | `20.27` / `100.0%` |
| `TMCV.NS`\* | `273` (`2025-11-12..2026-12-18`) | **`NO_DEMONSTRATED_EDGE`** (3/3) | `OUTPERFORMS_BASELINE` (`ar_bic`) | `NO_DEMONSTRATED_EDGE` | `21.42` / `95.8%` |

\* *Corporate-action caveat:* `TMCV.NS` contains `273` post-demerger sessions only (small sample). Yahoo Finance maps continuous pre-demerger `INE155A01022` history onto `TMPV.NS`.

### Phase 3 API Endpoints (`/api/forecast/*`) & Frontend

- `GET /api/forecast/status` · `POST /api/forecast/run` · `POST /api/forecast/validate` · `GET /api/forecast/history/{ticker}` · `GET /api/forecast/evaluation/{ticker}` · `GET /api/forecast/baselines/{ticker}` · `GET /api/forecast/diagnostics/{ticker}`
- Persisted append-only audit store: `data/forecast_audit.sqlite3` (gitignored).
- Frontend workspace: **`ForecastIntegrityWorkspace.tsx`** (`#forecast-integrity`).

### Local Phase 3 Command

```powershell
uv run python backend/scripts/evaluate_phase3.py
```

### Phase 3.1: 5-Year Calibration, Corporate-Action Isolation & Official NSE Calendar

- **Official Offline NSE Calendar (`calendar.py`, `nse-cal-2024-2027-v1`):** Replaces `pd.bdate_range` with published 2024–2026 weekday holidays (plus projected 2027 dates and verified special sessions like `2026-11-08` Muhurat Trading). Zero runtime network calls.
- **Corporate-Action Entity Isolation (`corporate_actions.py`):** Verified from Yahoo Finance `TMPV.NS` data that `2025-10-13` (`₹660.75`) → `2025-10-14` (`₹395.45`) contains a **`-40.15%` ex-demerger cliff**.
  - `TMPV` strictly excludes **`944`** pre-demerger sessions (`< 2025-10-14`, retains `292` clean post-demerger sessions).
  - `TATAMOTORS_LEGACY` strictly excludes **`292`** post-demerger sessions (`> 2025-10-13`, retains `944` clean combined sessions).
  - `TMCV` retains `273` verified post-listing sessions (`>= 2025-11-12`).
- **Prediction Interval Calibration Comparison (`calibration.py`):** Leak-free rolling comparison of `residual_sqrt_h`, `empirical_quantile`, and finite-sample `split_conformal` with **Wilson 95% coverage confidence intervals**. On `RELIANCE`, `HDFCBANK`, `INFY`, and `TCS` (`5y`, `1,236` obs, `120` origins, `h=5`), `residual_sqrt_h` achieved `93.3%`–`95.0%` empirical 95% coverage (lowest `IS95`); `split_conformal` achieved `91.4%`–`95.2%` and beat `empirical_quantile` (`87.6%`–`90.5%`) across all four stocks.
- **Hardened DM Test (`diagnostics.py`):** Adds **95% HAC improvement confidence intervals** and enforces **`n >= 20`** before allowing `OUTPERFORMS_BASELINE`.
- **Live 5-Year NSE Benchmark (`backend/evaluations/reports/phase3_1_eval_report.json`, `42` runs in `137.4s`):**
  - Across **all 5 established histories** (`RELIANCE`, `HDFCBANK`, `INFY`, `TCS`, `TATAMOTORS_LEGACY` — `944`–`1,236` obs, `120` origins each):
    - Adjusted price (`h=1, 5, 20, 60`): **`20/20` → `NO_DEMONSTRATED_EDGE`**.
    - Log return (`h=5`): **`5/5` → `NO_DEMONSTRATED_EDGE`**.
    - Volatility (`h=5`): **`5/5` → `OUTPERFORMS_BASELINE`** (`naive_random_walk`, `ewma_vol`, `ar_bic` — classic volatility clustering).
  - Short post-demerger windows (`TMPV` `292` obs / `h=60` = `87` origins; `TMCV` `273` obs / `h=60` = `78` origins) emit explicit `sample_size_warning` flags (`< 100` origins).

## Phase 4: Statistical Risk & Portfolio Intelligence

Built as a separate, CPU-only, **₹0 recurring-cost** subsystem under
`backend/app/risk_intelligence/` (zero extra dependencies, zero LLM calls).
All existing Phase 1–3 endpoints and `BUY/HOLD/SELL` logic remain untouched.

### Capabilities

- **Return & Data Foundation (`returns.py`):** Explicit `simple`, `log`, and `price` returns; reuses Phase 3.1 corporate-action isolation (`TMPV >= 2025-10-14`, `TMCV >= 2025-11-12`, `TATAMOTORS_LEGACY <= 2025-10-13`) and offline NSE calendar (`nse-cal-2024-2027-v1`). Never forward-fills large gaps.
- **Individual Asset Risk (`asset_risk.py`):** Daily/annualized/rolling (`20`/`60`/`252`)/EWMA volatility; downside & semi-deviation, max/current/avg drawdown, durations & recovery; **positive-loss VaR** (Historical, Gaussian, MLE Student-`t`, EWMA) at `95%`/`99%` across `1`, `5`, and `20` sessions (exact aggregated multi-session returns; $\sqrt{t}$ shown separately as approximation); true conditional **Historical CVaR / Expected Shortfall**; skewness, excess kurtosis, extreme-loss frequency; risk-adjusted ratios (Sharpe/Sortino return `null` when no `annual_risk_free_rate` is supplied — never fabricated); moving-block bootstrap 95% CIs.
- **Portfolio Risk & Attribution (`portfolio.py`):** Long-only validation (explicit opt-in for short/leverage), cash exposure, complete-case return alignment, sample & **Ledoit-Wolf shrinkage** covariance (`sklearn.covariance.LedoitWolf`), exact Euler volatility decomposition ($\sum CCR_i = \sqrt{w^\top \Sigma w}$), Top-1/Top-5/HHI/effective-N concentration, sector/industry/asset-class exposures.
- **Stress Testing (`stress.py`):** Worst observed 20- and 60-session historical windows, deterministic hypothetical shocks (no fabricated probabilities), and reverse stress test solving uniform shock to hit target loss.
- **VaR & ES Backtesting (`backtest.py`):** Rolling out-of-sample exceptions, **Kupiec POF** ($\chi^2_1$), **Christoffersen independence** ($\chi^2_1$), **Conditional Coverage** ($\chi^2_2$), and **Acerbi-Szekely `Z2` ES statistic** (with low-power warnings).
- **Immutable Audit Store & APIs (`store.py`, `api.py`):** `data/risk_audit.sqlite3` (gitignored); 8 FastAPI endpoints under `/api/risk/*` (`status`, `benchmarks`, `asset/analyze`, `portfolio/analyze`, `portfolio/contributions`, `portfolio/stress`, `portfolio/validate`, `history/{analysis_id}`).
- **Frontend (`RiskIntelligenceWorkspace.tsx`):** 5 tabs — Individual Asset Risk, Portfolio Overview, Risk Attribution, Stress Testing, and Model Validation.

### Live 5-Year NSE Benchmark (`backend/evaluations/reports/phase4_eval_report.json`)

| Instrument | Obs | Ann. Vol | Max DD | 1d 95% Hist. VaR | 1d 95% Hist. CVaR |
| --- | ---: | ---: | ---: | ---: | ---: |
| `RELIANCE` | `1,236` | `22.51%` | `-27.18%` | `2.07%` | `3.00%` |
| `HDFCBANK` | `1,236` | `21.30%` | `-31.74%` | `2.05%` | `3.11%` |
| `INFY` | `1,236` | `26.60%` | `-48.17%` | `2.65%` | `3.82%` |
| `TCS` | `1,236` | `23.31%` | `-53.39%` | `2.15%` | `3.30%` |
| `TMPV` (post-demerger) | `292` | `31.68%` | `-38.93%` | `3.16%` | `4.61%` |
| `TMCV` (post-listing) | `273` | `37.85%` | `-29.08%` | `3.49%` | `4.97%` |

- **4-Stock + 10% Cash Portfolio (`RELIANCE`/`HDFCBANK`/`INFY`/`TCS`, `n=1,235` sessions):** `vol_ann = 15.13%`, `Σ CCR = 0.1513` (**`diff = 0.00e+00`, `reconciled = True`**), Ledoit-Wolf shrinkage `0.0171`.
- **95% 1-day VaR/ES Backtest (`n=983` out-of-sample sessions, expected `49.1` exceptions):**
  - `student_t`: `48` (`4.88%`), Kupiec **`p=0.8659`**, Acerbi-Szekely **`ES Z2=+0.0079`**
  - `gaussian`: `46` (`4.68%`), Kupiec `p=0.6414`, `ES Z2=-0.0668`
  - `ewma`: `45` (`4.58%`), Kupiec `p=0.5381`, `ES Z2=-0.0386`
  - `historical`: `56` (`5.70%`), Kupiec `p=0.3263`, `ES Z2=-0.1393`

### Phase 4.1: Backtesting Integrity, Portfolio Realism & Bootstrap Sensitivity

- **Complete VaR/ES Backtesting (`backtest.py`):** Reports Kupiec POF, Christoffersen independence (with transition counts `n00..n11` and safe edge-case handling for `0`/all exceptions), Christoffersen Conditional Coverage, and **centered moving-block bootstrap Acerbi-Szekely `Z2` ES p-values** (`block=5`, `400` resamples, seed `42`). Explicitly distinguishes *failure to reject* from *proof a model is correct*; removed single green `"PASS"` badge from UI.
  - `historical`: `56/49.1`, `Kupiec p=0.3263`, `Ind p=0.6437`, `CC p=0.5550`, `ES Z2=-0.1393 (boot p=0.1950)`
  - `gaussian`: `46/49.1`, `Kupiec p=0.6414`, `Ind p=0.2334`, `CC p=0.4412`, `ES Z2=-0.0668 (boot p=0.3400)`
  - `student_t`: `48/49.1`, `Kupiec p=0.8659`, `Ind p=0.2976`, `CC p=0.5731`, `ES Z2=+0.0099 (boot p=0.5275)`
  - `ewma`: `45/49.1`, `Kupiec p=0.5381`, `Ind p=0.5191`, `CC p=0.6720`, `ES Z2=-0.0386 (boot p=0.4075)`
- **Realistic Portfolio Rebalancing & Cost Model (`rebalancing.py`, `POST /api/risk/portfolio/compare-rebalancing`):** Supports `BUY_AND_HOLD`, `MONTHLY_REBALANCE`, `QUARTERLY_REBALANCE`, and `CONSTANT_WEIGHT` with explicit user-supplied cash return and bps transaction cost/slippage (`5y` NSE 4-stock + 10% cash, `0%` cash, `10 bps` txn cost):
  - `BUY_AND_HOLD`: `0` events, `0.0%/yr` turnover, gross `1.30%` / net `1.30%`, vol `14.84%`
  - `QUARTERLY_REBALANCE`: `20` events, `11.0%/yr` turnover, gross `3.56%` / net `3.46%`, vol `15.21%`
  - `MONTHLY_REBALANCE`: `60` events, `21.7%/yr` turnover, gross `5.43%` / net `5.23%`, vol `15.19%`
  - `CONSTANT_WEIGHT`: `1,234` events, `94.9%/yr` turnover, gross `5.04%` / net **`4.16%`** (`88 bps` cost drag), vol `15.20%`
- **Bootstrap Block-Length Sensitivity (`block ∈ {5, 10, 20}`):** Portfolio vol 95% CIs remain stable (`[0.1423, 0.1611]`, `[0.1422, 0.1609]`, `[0.1404, 0.1618]`).
- **Expanded Historical Stress Windows (`stress.py`):** Records `cumulative_loss`, `worst_session_loss`, and `recovery_sessions` (e.g., worst 60-session window `2026-01-01..2026-03-30`: `-19.87%`, worst day `-3.17%`, not yet recovered).

## Phase 5: Unified Research & Decision Intelligence Platform

Unifies Phases 1–4.1 behind one shared **`ResearchContext`** contract, one central
company workspace, and a **deterministic 8-section Research Report Assembler**
(`backend/app/platform/`, **`llm_used = false`**, **₹0 recurring runtime cost**).

### Unified Architecture

- **`ResearchContext` (`backend/app/platform/schemas.py`):** Common immutable identifier contract (`research_id`, `company_id`, `legal_issuer`, `ticker`, `exchange`, `isin`, `research_as_of_date`, `data_retrieved_at`, `reporting_period`, `selected_document_ids`, `source_manifest_version`, `financial_fact_snapshot_version`, `forecast_run_ids`, `risk_analysis_ids`, `configuration_version`).
- **Explicit Capability States:** `AVAILABLE`, `PARTIALLY_AVAILABLE`, `MISSING_DATA`, `INACCESSIBLE`, `STALE`, `NOT_APPLICABLE`.
- **8-Section Deterministic Report (`report_engine.py`):**
  1. Company Profile & Corporate-Action Lineage (`TATAMOTORS_LEGACY` / `TMPV` / `TMCV` preserved)
  2. Data Coverage & Source Freshness (accounting origins `domestic_indian_statutory` vs. `sec_form_20f`)
  3. Financial Evidence & Claim Verification (citations + 6 deterministic verdicts)
  4. Fundamental Analysis (exact `Decimal` metrics; banking-safe separation)
  5. Forecast Integrity & Out-of-Sample Validation (latest run or Phase 3.1 snapshot)
  6. Statistical Risk, Drawdowns & Backtesting (latest snapshot + Phase 4.1 rebalancing/backtest reference)
  7. Missing Evidence, Data Gaps & Analytical Limitations
  8. Provenance & Reproducibility Audit Trail (SHA-256 report digest)
- **Immutable Report Store & APIs (`store.py`, `api.py`):** `data/research_reports.sqlite3` (gitignored); endpoints:
  - `GET /api/platform/status` · `GET /api/platform/companies` · `GET /api/platform/companies/{ticker}/overview`
  - `POST /api/platform/reports/generate` · `GET /api/platform/reports` · `GET /api/platform/reports/{research_id}` · `GET /api/platform/reports/{research_id}/markdown`
- **Frontend (`UnifiedResearchWorkspace.tsx`):** Single company overview with explicit capability badges, cross-module jump links, live 8-section report generation, and one-click **Markdown** / **JSON** export.
- **Coding Model vs. Runtime:** An AI coding assistant assisted during software development; at runtime, FinQuant-AI executes **zero LLM/API calls** with **₹0 recurring cost**.

## Phase 5.1: End-to-End Integration, Report Validation & Product Readiness

Hardens cross-module integration, reproducibility, provenance tagging, exports, security, and local-vs-serverless transparency (`feat/phase-5-1-product-readiness`, **zero LLM**, **₹0 recurring cost**).

### Key Hardening Upgrades

- **Canonical Report Reproducibility (`report_engine.py`, `store.py`):** Separates deterministic `content_sha256` (excludes volatile `research_id` and timestamps) from envelope `report_sha256`, hashes active financial facts directly (`financial_fact_content_sha256`), records `formula_versions` + `report_template_version` (`unified-dossier-v2`), enforces append-only SQLite immutability (`INSERT` rejects overwrites), and exposes `GET /api/platform/reports/{research_id}/reproducibility`.
- **Typed Numeric Claim Tagging (`schemas.py`):** Every numeric claim in report Sections 3–6 is tagged as `SOURCE_FACT`, `NORMALIZED_FACT`, `CALCULATED_METRIC`, `MODEL_ESTIMATE`, `USER_ASSUMPTION`, or `HYPOTHETICAL_SCENARIO` with unit, currency, period, legal issuer, basis, standard, source document/page, and `formula_id`.
- **Portfolio Risk & Forecast Linkage:** Wires `RiskAuditStore` (`list_by_symbol` / `get`) and `ForecastAuditStore` (`get`) into `assemble_research_report()`, allowing explicit attachment of immutable `forecast_run_ids` and multi-asset `risk_analysis_ids` (marking missing IDs honestly as `unavailable`).
- **7-Indicator Coverage Dashboard (`GET /api/platform/dashboard/summary`):** Separately reports `official_filings`, `financial_statements`, `banking_metrics`, `historical_prices`, `forecast_validation`, `risk_analysis`, and `human_reviewed_facts` for all 7 issuers with `overall_quality_score = null` (never fabricated; market prices never imply filing coverage).
- **Safe Complete Exports:** Untruncated **Markdown** (`/markdown`), **JSON** (`/{research_id}`), formula-injection-neutralized **CSV** (`/csv`), and XSS-escaped print-friendly **HTML/PDF** (`/html`).
- **Human-Review Authorization Modes:** `POST /api/financial/facts/{fact_id}/review` and `GET /api/financial/review/queue` enforce three consistent modes (also reported by `/api/platform/runtime-capabilities` and `/api/platform/status`):
  - `development_unauthenticated` (local dev, no `FINQUANT_REVIEW_API_KEY`): `write_enabled=true`
  - `token_protected` (any env with `FINQUANT_REVIEW_API_KEY`): requires `X-Review-Key` via constant-time comparison (`401` otherwise); browser UI remains read-only (`write_enabled=false`)
  - `disabled` (Vercel deployment without `FINQUANT_REVIEW_API_KEY`): rejects POST submissions with `503` and keeps the queue read-only (`write_enabled=false`)

### Local vs. Serverless (Vercel) Capability Matrix

| Capability | Local Python Runtime | Vercel Serverless (`VERCEL=1`) |
| --- | --- | --- |
| Core quant engine (`/api/analyze`, `BUY/HOLD/SELL`) | Available | Available (ephemeral `/tmp` cache) |
| Bundled Apple RAG (`app/rag/data/**`) | Available | Available (`vercel.json` `includeFiles`) |
| SQLite persistence (`analyses`, `facts`, `forecast`, `risk`, `reports`) | Available (writable disk) | **Disabled** (`persistence_enabled=false`) |
| Dense retrieval / reranking (`faiss-cpu`, `sentence-transformers`) | Available (optional `dense` group) | **Not bundled** in core deps |
| PDF ingestion (`pypdf`) | Available (optional `pdf` group) | **Not bundled** in core deps |
| India filings, FAISS index & eval snapshots | Available locally | **Not included** in current `vercel.json` `includeFiles` |

Live runtime audit is exposed at `GET /api/platform/runtime-capabilities`.

## Disclaimer

Research and education only. Results are uncertain, provider data is unaudited,
and outputs are not personalized financial advice or guarantees.
