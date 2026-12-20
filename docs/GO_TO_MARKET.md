# FinQuant Go-to-Market Plan (Draft Hypothesis)

*No traction, users, revenue, or partnerships are claimed. All pricing and conversion assumptions require validation.*

## 1. Initial Target Customer & Positioning
- **Target Buyer:** Independent Indian equity research analysts, boutique research desks, and serious fundamental investors who manually inspect NSE/BSE/SEC filings every quarter.
- **One-Sentence Positioning:** *FinQuant turns lengthy Indian corporate filings into source-linked financial facts, period reconciliations, and honest quantitative risk diagnostics — so analysts spend time thinking, not copy-pasting.*
- **Acquisition Layer:** Public **Markets** homepage (`Indian Markets, Decoded.`) attracts equity-interested visitors into Equity Profiles, then converts high-intent readers into **Filings to Insight** and **Quant Lab**.

## 2. Draft Pricing Hypotheses (INR — Unvalidated)
- **Free (₹0):** Tracked markets overview, equity profiles, 10 device-local watchlist items, 15 filing searches/mo.
- **Pro (₹999/mo or ₹9,990/yr — hypothesis):** Full Filings to Insight, 250 filing queries/mo, 30 reproducible dossier exports/mo, Quant Lab, up to 10 saved portfolios.
- **Analyst / Team (₹3,999/mo or ₹39,990/yr — hypothesis):** 5 seats, 1,500 filing queries/mo, immutable review overlays, 200 dossier exports/mo.

## 3. Route to First 3 Genuine Paying Pilot Customers
1. **Approach:** 15–20 independent Indian equity analysts / boutique PMS research associates / finance-focused educators identified via public LinkedIn profiles & CFA/finance communities (owner-approved manual outreach only).
2. **Demo Workflow:** Live 10-minute walkthrough on **Reliance Industries FY2025-26** — Markets → Equity Profile → Financials (`Decimal` math) → Claim Verification (`PARTIALLY_SUPPORTED` on an overstated claim) → `TMPV`/`TMCV` demerger boundary → Reproducible 8-section dossier export.
3. **Pilot Offer:** 30-day narrowly scoped pilot on 5–10 requested NSE issuers with direct founder support. Only a signed/paid commitment counts as validation (interviews & waitlist signups do not).
4. **Refusal Protocol:** Log exact reason (missing issuer coverage, price too high, weak trust, Screener/Tijori good enough, compliance barrier) and iterate the wedge before building extra features.

## 4. Privacy-Respecting Product Analytics Taxonomy
Events (no personal financial holdings or portfolio values ever sent to analytics):
- `page_view` (route category)
- `search_query` (length bucket, hit count)
- `equity_profile_viewed` (ticker, tab)
- `watchlist_updated` (action: add/remove)
- `research_query_submitted` (ticker, basis, generation_status)
- `report_exported` (format: md/json/csv/html)
- `pricing_viewed` (billing toggle)
- `waitlist_submitted` (role, persistence status)
