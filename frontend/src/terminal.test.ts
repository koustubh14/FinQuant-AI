import { describe, expect, it } from 'vitest'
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
})
