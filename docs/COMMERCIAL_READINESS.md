# FinQuant Commercial Readiness & Launch Gates

*Updated: 2026-12-21 IST.*

**FinQuant is NOT yet cleared to charge paying customers.** Every gate below must be completed and verified by the business owner before enabling live checkout.

| # | Launch Gate | Current Status | Required Owner Action | Blocks Preview? | Blocks Commercial Launch? |
| --- | --- | --- | --- | :---: | :---: |
| 1 | **Market-data commercial licence** | **BLOCKED** (`commercial_use_licensed = false`) | Execute written data agreement with **NSE Data & Analytics Ltd.** or an NSE-authorized real-time/delayed data vendor covering commercial display, redistribution, caching, and derived data. `yfinance` is dev/Preview only. | No | **YES** |
| 2 | **SEBI regulatory review** | **BLOCKED** | Engage qualified Indian securities counsel to assess *SEBI (Research Analysts) Regulations, 2014* (including Third Amendment Regs, 2024 eff. Dec 16, 2024; Aug 2025 consolidated text; Circular `SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2025/105`) and *Investment Advisers Regulations* for the exact paid service. Do not imply registration or publish personalised BUY/SELL advice. | No | **YES** |
| 3 | **Durable database & Auth** | **NOT CONFIGURED** | Provision managed PostgreSQL (e.g., Supabase Postgres), apply `backend/app/commercial/schema.sql`, set `DATABASE_URL`, `SUPABASE_URL`, and `SUPABASE_JWT_SECRET`, and verify per-user isolation in deployed Preview. | No | **YES** |
| 4 | **Payments (Razorpay)** | **STUB / TEST FIXTURES ONLY** | Complete merchant KYC, create test-mode plans matching `backend/app/commercial/plans.py`, set `RAZORPAY_*` env vars, verify end-to-end sandbox webhook lifecycle before enabling live charges. | No | **YES** |
| 5 | **Legal pages & business identity** | **DRAFT** | Replace DRAFT Terms, Privacy (DPDP Act 2023), and Risk Disclosure pages with counsel-reviewed text and real legal entity name, registered address, CIN, and grievance officer contact. | No | **YES** |
| 6 | **Support, refund & billing ops** | **PENDING** | Define support SLA, cancellation/refund policy, GST invoicing workflow, and monitoring/backup plan. | No | **YES** |
| 7 | **Customer willingness-to-pay validation** | **NOT STARTED** | Run founder-led design-partner pilots (see `docs/CUSTOMER_DISCOVERY.md`); confirm 3+ genuine paid pilot conversions before scaling spend. | No | Recommended |

## Official Sources Consulted (2026-12-21)
- SEBI Research Analysts Regulations 2014 (consolidated through Aug 2025): `https://www.sebi.gov.in` (Legal → Regulations)
- NSE Data & Analytics Ltd. Authorized Real-Time Data Vendors & Data Sharing Policy: `https://www.nseindia.com`
