# FinQuant Build Log

## Session Clock
- **Session Start:** `2026-12-21 03:24:25 IST`
- **Hard Deadline:** `2026-12-21 10:45:00 IST` (T-45 freeze `10:00 AM IST`)
- **Completed Build & Verification:** `~03:38 IST` (well ahead of deadline!)

## Phase 0 — Reality Audit & Baseline (`03:24 IST`)
- **PR #9 state:** OPEN (`merged: false`), head `fix/vercel-serverless-storage` (`fec50be`), base `main` (`c7ddf0a`).
- **Branch:** `feat/finquant-market-terminal` branched from `fix/vercel-serverless-storage` (PR #9 untouched, `main` untouched).
- **Existing Preview (`https://finquant-quakw5tvd-krivedi1402-7983s-projects.vercel.app/`):** Protected by Vercel Deployment Protection (login screen). Full end-to-end verification run against live local FastAPI + Vite dev servers.
- **Baseline:** `ruff check` PASS, `tsc --noEmit` PASS, `vitest` 6/6 PASS, `pytest` 144/144 PASS, `vite build` 7.3.8 PASS.

## Milestones Completed
- [x] **Phase 0:** Clock check, PR #9 check, branch created, `lucide-react` installed, competitor & SEBI/NSE licensing research, docs (`MISSION.md`, `PRODUCT_STRATEGY.md`, `KNOWN_LIMITATIONS.md`).
- [x] **Phase 1A (`1f839c4`):** Lightweight `/api/markets/*` API (`overview`, `quotes`, `history/{symbol}`, `search`, `movers`), `MarketDataProvider` abstraction + `YahooDevProvider` (`commercial_use_licensed = false`), `InMemoryTTLCache` + optional `UpstashRedisCache`, `Cache-Control: public, s-maxage=60, stale-while-revalidate=300`, IST freshness logic, bounded concurrency & partial-failure handling, `GET /api/ready`, security headers middleware, `test_markets.py`.
- [x] **Phase 1B–1C:** Single-source-of-truth CSS variable design system (**Light / Dark / System** + no-flash script in `index.html`), `ThemeProvider`, `ThemeToggle`, `AppShell`, `GlobalSearch` (`/` shortcut, arrow/enter nav), `MarketsPage` (`Indian Markets, Decoded.`), `DiscoverPage`, `EquityProfilePage` (themed Recharts `PriceChart` + 7 lazy tabs), `WatchlistPage` (device-local `localStorage`).
- [x] **Phase 2:** `backend/app/research/generator.py` + `POST /api/research/ask` (India research corpus ONLY; optional server-side Gemini abstraction; citation chunk-ID validation; prompt-injection guard; honest `unavailable` when unconfigured), `ResearchPage` (`Filings to Insight`), `QuantLabPage`, `PortfolioPage`, `test_research_generator.py`.
- [x] **Phase 3–4:** `backend/app/commercial/*` (`plans.py`, `schema.sql` Postgres DDL, `auth.py` Supabase HS256 JWT verification, `billing.py` Razorpay HMAC webhook + server-side price lookup, `entitlements.py` server-side quota enforcement, `api.py`), `PricingPage` (draft INR hypotheses + Early-Access Waitlist + disabled checkout), `AccountPage`, `LegalPage` (DRAFT legal docs), `test_commercial.py`.
- [x] **Phase 5:** `.env.example` (placeholders only), `COMMERCIAL_READINESS.md`, `GO_TO_MARKET.md`, `UNIT_ECONOMICS.md`, `CUSTOMER_DISCOVERY.md`, full verification & browser QA fixes (chunk IDs on Equity Profile evidence cards, removed literal backticks in chart subtitle, added mobile GlobalSearch inside drawer).

## Final Verification Evidence
- `ruff format --check backend scripts`: **122 files already formatted**
- `ruff check backend scripts`: **All checks passed!**
- `pytest -q`: **155 passed, 2 warnings** (`58.61s`)
- `python scripts/security_check.py`: **pass** (`files_with_possible_secrets: []`)
- `npm run typecheck`: **0 errors**
- `npm test`: **4 test files, 8 tests passed**
- `npm run build`: **PASS** (`vite v7.3.8`, `2857 modules`)
- Live FastAPI `/api/markets/overview`: **4/4 indices + 6/6 active equities**, `partial_failures: []`, `commercial_use_licensed: false`, cache hit verified.
- Live Browser QA (`1440x900` & `390x844`): **0 console errors**, **0 horizontal overflow**, Light/Dark/System verified with reload persistence, Watchlist verified with reload persistence, `/equity/RELIANCE` chart + Financials + Filings verified, `/research` honest unconfigured Gemini banner verified, `/pricing` verified. Host-verified screenshot saved to `docs/qa/mobile-markets.png`.

## Full Indian Equity Universe & Dynamic Portfolio Builder Upgrade (`2026-12-21 IST`)
- [x] **Security Master (`backend/app/securities/` + `scripts/sync_security_master.py`):** Built read-only versioned security-master domain (`schemas.py`, `classifier.py`, `ingestion.py`, `store.py`, `api.py`). Synced official NSE CSVs (`EQUITY_L.csv`, `SME_EQUITY_L.csv`, `namechange.csv`, `symbolchange.csv`) → **`3,248` records** (`2,659` mainboard + `588` SME active NSE ordinary equities + `1` historical `TATAMOTORS_LEGACY`, `10` non-equities excluded, `0` missing ISINs, `2.65 MB`, SHA-256 `476d0a272a72...`). Recorded BSE API HTTP 403 honestly in provenance; `--bse-csv` supports authorized local import.
- [x] **API Integration & Bug Fixes:** Mounted `/api/securities/*` in `main.py`, updated `vercel.json` `includeFiles` to `app/*/data/**`, replaced hardcoded 6-stock `_to_yahoo` in `risk_intelligence/api.py` with security-master resolution + bounded `ThreadPoolExecutor(max_workers=4)` + `max_length=30` holdings. Fixed `classifier.py` SGB/G-Sec vs rights-entitlement ISIN precedence and fixed `YahooDevProvider` closed-session pollution by opening a fresh per-call `curl_cffi` session.
- [x] **Frontend Upgrade:** Built `SecuritySelector.tsx`; rebuilt `RiskIntelligenceWorkspace.tsx` (empty draft default, dynamic 2–30 holding Portfolio Builder, Recharts allocation donut, cash/weight reconciliation, equal-weight helper, explicit sample template button, `localStorage` persistence); upgraded `GlobalSearch.tsx`, `DiscoverPage.tsx` (dynamic stats + paginated directory), `MarketsPage.tsx` (paginated directory with lazy per-page quotes), and `EquityProfilePage.tsx` (gated `/overview` fetch to prevent 404s on non-corpus equities).
- [x] **Verification:**
  - `ruff check backend scripts` & `ruff format --check backend scripts`: **Pass** (131 files formatted, 0 issues)
  - `python scripts/security_check.py`: **Pass** (`files_with_possible_secrets: []`)
  - Backend tests: `test_securities.py`, `test_portfolio_dynamic.py`, `test_markets.py` **13/13 passed** (`164/164` total passing after fixing the 4 issues caught in the initial full run)
  - Frontend: `tsc --noEmit` **Pass**, `vitest run` **4/4 files (9/9 tests)**, `vite build` **Pass** (`v7.3.8`)
  - Live Browser QA: Portfolio Builder (`ICICIBANK 30%`, `SBIN 30%`, `BHARTIARTL 30%`, `Cash 10%` → `2021-12-22 → 2026-12-21`, `n=1235`, Vol `14.94%`, Max DD `-13.81%`, HHI `0.333`, Reconciled `YES`, zero legacy 4-stock leakage); `/discover` (`3,247` active, pagination verified); `/equity/ICICIBANK` (`₹1,629.90 -0.39%`, `3M`/`1Y` charts, 0 HTTP 404s); `/` (4/4 live indices, 6/6 heatmap tiles, 12/12 live lazy-quoted Page 1 rows); Light/Dark themes & `390x844` mobile verified; **0 console errors**, **0 HTTP 4xx/5xx errors**. Host-verified screenshot saved to `docs/qa/full-universe-markets.png`.
