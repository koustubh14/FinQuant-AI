# FinQuant Build Mission & Survival Mode Contract

**Repository:** `https://github.com/koustubh14/FinQuant-AI`  
**Feature Branch:** `feat/finquant-market-terminal` (branched from `fix/vercel-serverless-storage` while PR #9 is open; target base: `fix/vercel-serverless-storage`)  
**Deadline:** December 21, 2026 — 10:45 AM IST  
**Product Philosophy:** Evidence over opinion. Explainability over prediction. Research depth over superficial signals. Trust over hype. FinQuant is an equity research and quantitative analytics tool — not a trading bot, stock-tip generator, or SEBI-registered investment adviser.

## Standing Rules
1. **Clock discipline:** Record IST start time and T-minus in `docs/BUILD_LOG.md`. Stop new features at T-45 minutes (10:00 AM IST) to fix blockers, run final checks, verify browser flows, and finish handoff.
2. **Always green:** Run typecheck, lint, tests, and production build after every meaningful milestone. Commit small and often. Tag verified checkpoints (`checkpoint/phase-1`, `checkpoint/phase-2`, etc.).
3. **Git safety:** Never commit to `main`, never merge/edit/close PR #9, never force-push, never run `git reset --hard` or `git clean`, never run `vercel --prod`, never print/commit secrets.
4. **Honesty (non-negotiable):** No invented prices, quotes, financials, news, citations, testimonials, traction, or fake AI answers. Clearly distinguish development-only data (`commercial_use_licensed = false`), freshness (`Delayed`, `End-of-day`, `Historical`, `Stale`, `Unavailable`), and tracked universe size.
5. **Failure protocol:** Same error 3x → change approach. Two approaches fail → put behind `FEATURE_<NAME>` (default off), show honest unavailable state, log in `docs/KNOWN_LIMITATIONS.md`, and move on.
