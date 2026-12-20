import { Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { searchMarkets } from '../services/api'
import type { MarketSearchResult } from '../types'

const QUICK_ISSUERS: MarketSearchResult[] = [
  { symbol: 'RELIANCE', yahoo_symbol: 'RELIANCE.NS', name: 'Reliance Industries Limited', exchange: 'NSE/BSE', sector: 'Energy & Conglomerate', isin: 'INE002A01018', in_research_corpus: true, is_active: true, provider: 'finquant_registry' },
  { symbol: 'TCS', yahoo_symbol: 'TCS.NS', name: 'Tata Consultancy Services Limited', exchange: 'NSE/BSE', sector: 'Information Technology', isin: 'INE467B01029', in_research_corpus: true, is_active: true, provider: 'finquant_registry' },
  { symbol: 'INFY', yahoo_symbol: 'INFY.NS', name: 'Infosys Limited', exchange: 'NSE/BSE', sector: 'Information Technology', isin: 'INE009A01021', in_research_corpus: true, is_active: true, provider: 'finquant_registry' },
  { symbol: 'HDFCBANK', yahoo_symbol: 'HDFCBANK.NS', name: 'HDFC Bank Limited', exchange: 'NSE/BSE', sector: 'Financial Services', isin: 'INE040A01034', in_research_corpus: true, is_active: true, provider: 'finquant_registry' },
  { symbol: 'TMPV', yahoo_symbol: 'TMPV.NS', name: 'Tata Motors Passenger Vehicles Limited', exchange: 'NSE/BSE', sector: 'Automobiles', isin: 'INE155A01022', in_research_corpus: true, is_active: true, provider: 'finquant_registry' },
  { symbol: 'TMCV', yahoo_symbol: 'TMCV.NS', name: 'Tata Motors Limited (Commercial Vehicles)', exchange: 'NSE/BSE', sector: 'Automobiles', isin: 'INE1TAE01010', in_research_corpus: true, is_active: true, provider: 'finquant_registry' },
]

export function GlobalSearch({ onSelect }: { onSelect: (symbol: string) => void }) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [results, setResults] = useState<MarketSearchResult[]>(QUICK_ISSUERS)
  const [activeIdx, setActiveIdx] = useState(0)
  const [loading, setLoading] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const onGlobalKey = (e: globalThis.KeyboardEvent) => {
      if (
        e.key === '/' &&
        document.activeElement?.tagName !== 'INPUT' &&
        document.activeElement?.tagName !== 'TEXTAREA' &&
        document.activeElement?.tagName !== 'SELECT'
      ) {
        e.preventDefault()
        inputRef.current?.focus()
        setOpen(true)
      }
    }
    const onClickOut = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    window.addEventListener('keydown', onGlobalKey)
    document.addEventListener('mousedown', onClickOut)
    return () => {
      window.removeEventListener('keydown', onGlobalKey)
      document.removeEventListener('mousedown', onClickOut)
    }
  }, [])

  useEffect(() => {
    const q = query.trim()
    if (!q) {
      setResults(QUICK_ISSUERS)
      setActiveIdx(0)
      return
    }
    const localMatches = QUICK_ISSUERS.filter(
      (i) =>
        i.symbol.toLowerCase().includes(q.toLowerCase()) ||
        i.name.toLowerCase().includes(q.toLowerCase()),
    )
    setResults(localMatches)
    setActiveIdx(0)
    const timer = window.setTimeout(() => {
      setLoading(true)
      searchMarkets(q)
        .then((res) => {
          if (res.results.length > 0) setResults(res.results)
        })
        .catch(() => {
          // keep local matches gracefully
        })
        .finally(() => setLoading(false))
    }, 220)
    return () => window.clearTimeout(timer)
  }, [query])

  const commit = (sym: string) => {
    setQuery('')
    setOpen(false)
    inputRef.current?.blur()
    onSelect(sym)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape') {
      setOpen(false)
      inputRef.current?.blur()
    } else if (e.key === 'ArrowDown') {
      e.preventDefault()
      setOpen(true)
      setActiveIdx((i) => Math.min(i + 1, Math.max(0, results.length - 1)))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActiveIdx((i) => Math.max(i - 1, 0))
    } else if (e.key === 'Enter' && results[activeIdx]) {
      e.preventDefault()
      commit(results[activeIdx].symbol)
    }
  }

  return (
    <div className="global-search" ref={wrapRef}>
      <Search size={14} className="global-search-icon" aria-hidden="true" />
      <input
        ref={inputRef}
        type="search"
        value={query}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setQuery(e.target.value)
          setOpen(true)
        }}
        onKeyDown={onKeyDown}
        placeholder="Search equity or ticker…"
        aria-label="Global equity search"
        aria-expanded={open}
        aria-autocomplete="list"
      />
      <kbd className="search-kbd" aria-hidden="true">/</kbd>
      {open ? (
        <div className="search-dropdown" role="listbox" aria-label="Search results">
          {loading ? <div className="search-empty muted tiny">Searching provider…</div> : null}
          {results.length === 0 ? (
            <div className="search-empty muted small">No matching equities found.</div>
          ) : (
            results.map((item, idx) => (
              <button
                key={`${item.symbol}-${item.exchange}`}
                type="button"
                role="option"
                aria-selected={idx === activeIdx}
                className={`search-option${idx === activeIdx ? ' active' : ''}`}
                onMouseEnter={() => setActiveIdx(idx)}
                onClick={() => commit(item.symbol)}
              >
                <div>
                  <span className="search-sym">{item.symbol}</span>
                  <span className="search-name muted">{item.name}</span>
                </div>
                <div className="search-meta">
                  {item.in_research_corpus ? (
                    <span className="pill-subtle">Filings</span>
                  ) : null}
                  <span className="muted tiny">{item.exchange}</span>
                </div>
              </button>
            ))
          )}
          <div className="search-footer muted tiny">
            Tracked Indian issuer registry first · Not complete NSE/BSE coverage
          </div>
        </div>
      ) : null}
    </div>
  )
}
