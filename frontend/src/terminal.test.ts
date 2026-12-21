import { describe, expect, it } from 'vitest'
import { validatePortfolioDraft } from './components/RiskIntelligenceWorkspace'
import type { DraftHolding } from './components/RiskIntelligenceWorkspace'
import { parseRoute } from './hooks/useRouter'
import { resolveTheme } from './theme/ThemeProvider'

describe('FinQuant Market Terminal core helpers', () => {
  it('parses all primary and secondary routes cleanly', () => {
    expect(parseRoute('/')).toEqual({ page: 'markets' })
    expect(parseRoute('/discover')).toEqual({ page: 'discover' })
    expect(parseRoute('/equity/reliance')).toEqual({ page: 'equity', ticker: 'RELIANCE' })
    expect(parseRoute('/watchlist')).toEqual({ page: 'watchlist' })
    expect(parseRoute('/research', '?ticker=infy')).toEqual({ page: 'research', ticker: 'INFY' })
    expect(parseRoute('/portfolio')).toEqual({ page: 'portfolio' })
    expect(parseRoute('/quant', '?ticker=tcs')).toEqual({ page: 'quant', ticker: 'TCS' })
    expect(parseRoute('/quant-lab', '?ticker=infy')).toEqual({ page: 'quant', ticker: 'INFY' })
    expect(parseRoute('/pricing')).toEqual({ page: 'pricing' })
    expect(parseRoute('/account')).toEqual({ page: 'account' })
    expect(parseRoute('/legal/privacy')).toEqual({ page: 'legal', doc: 'privacy' })
    expect(parseRoute('/nonexistent')).toEqual({ page: 'markets' })
  })

  it('resolves Light, Dark, and System themes accurately', () => {
    expect(resolveTheme('light', 'dark')).toBe('light')
    expect(resolveTheme('dark', 'light')).toBe('dark')
    expect(resolveTheme('system', 'dark')).toBe('dark')
    expect(resolveTheme('system', 'light')).toBe('light')
  })

  it('validates dynamic portfolio draft weights, cash, duplicates, and bounds', () => {
    const mk = (ticker: string, weight_pct: number, exchange: 'NSE' | 'BSE' = 'NSE'): DraftHolding => ({
      security_id: `SEC-${ticker}`,
      ticker,
      legal_name: `${ticker} Limited`,
      isin: null,
      exchange,
      available_exchanges: [exchange],
      market_segment: 'MAINBOARD',
      weight_pct,
      sector: 'Unspecified',
      industry: 'Unspecified',
      in_research_corpus: false,
    })

    // Valid 3-holding + 10% cash portfolio
    expect(validatePortfolioDraft([mk('ICICIBANK', 30), mk('SBIN', 30), mk('BHARTIARTL', 30)], 10).valid).toBe(true)

    // Fewer than 2 holdings rejected
    expect(validatePortfolioDraft([mk('ICICIBANK', 100)], 0).valid).toBe(false)

    // Non-reconciled total rejected
    const bad = validatePortfolioDraft([mk('ICICIBANK', 40), mk('SBIN', 40)], 10)
    expect(bad.valid).toBe(false)
    expect(bad.unallocatedPct).toBe(10)

    // Negative weight rejected
    expect(validatePortfolioDraft([mk('ICICIBANK', -10), mk('SBIN', 110)], 0).valid).toBe(false)

    // Duplicate security rejected
    expect(validatePortfolioDraft([mk('ICICIBANK', 50), mk('ICICIBANK', 50)], 0).valid).toBe(false)
  })
})
