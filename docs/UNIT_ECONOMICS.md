# FinQuant Unit Economics Model (Assumptions Only)

*Updated: 2026-12-21 IST. Unknown vendor fees are explicitly marked **UNKNOWN** — never fabricated as zero.*

## 1. Cost Structure Drivers
| Cost Line | Unit | Current Dev/Preview Cost | Commercial Production Estimate |
| --- | --- | --- | --- |
| Market data (NSE licensed feed) | Monthly platform fee | ₹0 (`yfinance` dev only — unlicensed) | **UNKNOWN** (requires NSE Data & Analytics Ltd. quote) |
| Hosting (Vercel Pro + Python) | Monthly fixed | ₹0 (Hobby preview) | ~$20/mo (~₹1,700) + overages *(verify current pricing)* |
| Managed Postgres + Auth (Supabase) | Monthly fixed | ₹0 (not connected) | ~$25/mo (~₹2,100) base Pro tier *(verify current pricing)* |
| LLM inference (Gemini optional) | Per 1K research answers | ₹0 (disabled / unconfigured) | **Variable** — gated by per-plan monthly quotas (`15`/`250`/`1,500`) |
| Document extraction / storage | Per filing | ₹0 (local CPU) | Negligible CPU + object storage |
| Payment gateway (Razorpay) | % per transaction | N/A (disabled) | Standard INR domestic fee ~2% + GST *(verify contract)* |

## 2. Safeguards Against Runaway Variable Cost
- Server-side plan quotas (`backend/app/commercial/plans.py`) enforced in `CommercialStore.check_and_consume()`.
- Optional Gemini generation stays disabled if `GEMINI_API_KEY` is blank or disabled via kill switch.
- Market GET endpoints use `Cache-Control: public, s-maxage=60, stale-while-revalidate=300` + bounded `ThreadPoolExecutor(max_workers=4)` + 18s batch timeout.
- **Break-even note:** Because commercial NSE market-data licensing is currently **UNKNOWN**, true gross margin per Pro subscriber (₹999/mo hypothesis) **cannot** be finalized until vendor quotes are obtained.
