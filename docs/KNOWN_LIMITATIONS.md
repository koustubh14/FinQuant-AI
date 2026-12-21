# FinQuant Known Limitations & Flagged Features

*Updated: 2026-12-21 IST.*

1. **Market Data Licensing (`commercial_use_licensed = false`):**
   - Current market quotes/history use `YahooDevProvider` (`yfinance`) for development and Preview only.
   - Yahoo Finance / `yfinance` does **not** grant commercial redistribution rights. Commercial launch requires a written license from NSE Data & Analytics Ltd. or an NSE-authorized real-time/delayed vendor.
2. **Security Master & Universe Scope:**
   - Security discovery now covers **`3,248` records** from official NSE reference CSVs (`2,659` active Mainboard + `588` active SME ordinary equities + `1` historical `TATAMOTORS_LEGACY`, `10` non-equity instruments excluded, `0` missing ISINs).
   - **BSE-only equities are not yet included** because BSE's automated scrip endpoint returned HTTP 403 (access controls respected; no bypass attempted). Supply an authorized local BSE master export via `scripts/sync_security_master.py --bse-csv <path>` to merge BSE-only equities and dual-listed scrip codes.
   - `sector`/`industry` remain `null` for securities outside the verified canonical registry (never hallucinated).
   - Draft portfolio holdings are persisted in device-local `localStorage` only (`finquant-portfolio-draft-v1`).
3. **India Filing Corpus Gaps (Dynamic at Runtime):**
   - `TCS` currently has 0 extracted filings/facts (`INACCESSIBLE` / `MISSING_DATA`) because automated NSE/IR downloads returned HTTP 403/timeout.
   - `HDFCBANK` (`US_GAAP`) and `INFY` (`IFRS`, `USD`) are sourced from official SEC Form 20-F filings, not domestic IndAS/RBI statutory annual reports.
   - `human_verified = 0` across extracted facts; human review writes are `disabled` on Vercel without `FINQUANT_REVIEW_API_KEY`.
4. **Hosted LLM Generation:**
   - Gemini generation is behind a clean server-side provider abstraction (`GEMINI_API_KEY`). When unconfigured, evidence retrieval remains fully functional and AI answer synthesis explicitly reports `unavailable` (never fabricated).
5. **Serverless Persistence (Vercel):**
   - On Vercel (`VERCEL=1`), local SQLite stores are disabled (`persistence_enabled = false`) to protect the read-only deployment filesystem. Watchlists, user accounts, and durable billing require managed PostgreSQL (e.g., Supabase Postgres) when deployed commercially.
6. **Live Billing & Regulatory Clearance:**
   - Razorpay Subscriptions integration is built behind a provider abstraction and tested with signed webhook fixtures only; live checkout is disabled until merchant credentials, legal review (SEBI RA/IA regulations), and production DB/auth are verified.
