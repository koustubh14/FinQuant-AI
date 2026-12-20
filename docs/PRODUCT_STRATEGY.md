# FinQuant Product Strategy & Competitive Wedge

*Date checked: 2026-12-21 IST. Facts vs. inferences are explicitly separated.*

## 1. Competitive Landscape (India Equity Research)
| Product | Core Job | Verified Pricing (INR) | Free → Paid Hook | Unmet Gap / Weakness |
| --- | --- | --- | --- | --- |
| **Screener.in** | Fundamental screener & 10y financial ratios | Free ₹0; Premium **₹4,999/yr** (incl. GST) | 50-company limit, Excel exports, Screener AI | Ratios lack page-level filing citations, consolidated/standalone reconciliation audit trails, or claim verification |
| **Tickertape** | Retail screener, scorecards & forecasts | Free ₹0; Pro **₹399/mo**, ₹899/qtr, **₹2,999/yr** | 247+ filters, scorecards, forecasts | Retail-oriented scorecards; limited source-grounded filing research workflow |
| **Trendlyne** | Screener, alerts, F&O & AI MCP connectors | Free ₹0; GuruQ ~₹310–390/mo (~₹1,890–2,090/yr); StratQ/SmartOptions ₹4,950–11,900/yr; AI MCP ~₹299/mo | Strategy suites, alerts, MCP | Broad feature matrix; lacks immutable fact-level provenance and analyst review queues |
| **Tijori Finance** | Granular operational & segment metrics | Free ₹0; **₹330/mo** or **₹3,500/yr** | 6,000+ operational metrics, 5 portfolios, 10 watchlists | Strong operational data, but no unified claim-verification + statistical forecast/risk validation workbench |

*(Sources: Official product/pricing summaries accessed 2026-12-21: screener.in, tickertape/tapetide, trendlyne.com, tijorifinance.com. Competitor weaknesses above are product inferences based on public feature sets, not direct customer interviews.)*

## 2. Business Wedge Decision Matrix (1–5 scale, 5 = strongest)
| Dimension | A. Retail Market Terminal | B. Filings-to-Insight Copilot (Selected Wedge) | C. Team Research Infrastructure |
| --- | :---: | :---: | :---: |
| Pain intensity | 2 | **5** | 4 |
| Frequency (quarterly/annual + ongoing) | 5 | **4** | 4 |
| Willingness to pay | 2 | **4** | 5 |
| Retention / workflow lock-in | 2 | **4** | 5 |
| Competitive crowding (5 = less crowded) | 1 | **4** | 4 |
| Acquisition feasibility (founder-led) | 2 | **4** | 3 |
| Data licensing cost feasibility | 1 | **4** | 3 |
| Regulatory exposure (5 = lower risk) | 4 | **4** | 4 |
| Time-to-value with existing codebase | 4 | **5** | 3 |
| **Total (out of 45)** | **23** | **38** | **35** |

## 3. Selected Initial Wedge (Hypothesis to Validate)
- **Primary Paid Product:** **FinQuant Filing Intelligence ("Filings to Insight")** — a source-grounded equity research & quantitative risk workbench for **independent Indian equity analysts, boutique research analysts, and serious fundamental investors**.
- **Acquisition & Discovery Layer:** The **Markets** homepage (`Indian Markets, Decoded.`) provides immediate visual credibility, tracked-universe price discovery, and seamless entry into every company's Equity Profile (`/equity/:ticker`), Financials, Filings & Evidence, and Quant Lab.
- **Buyer / User:** Independent equity analyst / research associate / serious retail fundamental investor.
- **Core Job:** Move from official NSE/BSE/SEC filings to verified financial facts, period-over-period comparisons, source-linked citations, and honest quantitative risk/forecast diagnostics without spreadsheet copy-paste errors or unverified LLM hallucinations.
- **Pricing Metric Hypothesis:** Monitored issuers + monthly evidence research briefs & exportable dossiers (INR draft tiers: Free ₹0, Pro ₹999/mo or ₹9,990/yr, Team ₹3,999/mo — **all marked as unvalidated draft hypotheses**).
- **Defensibility:** Canonical Indian issuer lineage (`TATAMOTORS_LEGACY` / `TMPV` / `TMCV`), exact `Decimal` fact normalization with page/document SHA-256 provenance, consolidated/standalone comparability guards, immutable human-review audit overlays, and deterministic report hashing.
