import { Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { searchSecurities } from '../services/api'
import type { SecuritySummary } from '../types'

export function GlobalSearch({ onSelect }: { onSelect: (symbol: string) => void }) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [results, setResults] = useState<SecuritySummary[]>([])
  const [total, setTotal] = useState(0)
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
      setResults([])
      setTotal(0)
      setActiveIdx(0)
      return
    }
    const timer = window.setTimeout(() => {
      setLoading(true)
      searchSecurities(q, { limit: 10, include_sme: true, include_historical: true })
        .then((res) => {
          setResults(res.results)
          setTotal(res.total_matching)
          setActiveIdx(0)
        })
        .catch(() => {
          setResults([])
          setTotal(0)
        })
        .finally(() => setLoading(false))
    }, 180)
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
      const item = results[activeIdx]
      commit(item.nse_symbol || item.bse_symbol || item.bse_scrip_code || item.security_id)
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
        placeholder="Search Indian equities or ISIN…"
        aria-label="Global equity search"
        aria-expanded={open}
        aria-autocomplete="list"
      />
      <kbd className="search-kbd" aria-hidden="true">/</kbd>
      {open ? (
        <div className="search-dropdown" role="listbox" aria-label="Search results">
          {!query.trim() ? (
            <div className="search-empty muted tiny">
              Type a company name, NSE/BSE ticker, or ISIN (e.g. ICICI Bank, SBIN, ITC, INE002A01018).
            </div>
          ) : null}
          {loading ? <div className="search-empty muted tiny">Searching NSE/BSE security master…</div> : null}
          {query.trim() && !loading && results.length === 0 ? (
            <div className="search-empty muted small">No matching equities found.</div>
          ) : null}
          {results.map((item, idx) => {
            const sym = item.nse_symbol || item.bse_symbol || item.bse_scrip_code || item.security_id
            return (
              <button
                key={item.security_id}
                type="button"
                role="option"
                aria-selected={idx === activeIdx}
                className={`search-option${idx === activeIdx ? ' active' : ''}`}
                onMouseEnter={() => setActiveIdx(idx)}
                onClick={() => commit(sym)}
              >
                <div style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  <span className="search-sym">{sym}</span>
                  <span className="search-name muted">{item.legal_name}</span>
                </div>
                <div className="search-meta">
                  {item.research_coverage.in_research_corpus ? (
                    <span className="pill-subtle">Filings</span>
                  ) : null}
                  {item.is_sme ? <span className="tag">SME</span> : null}
                  <span className="muted tiny">{item.exchange}</span>
                </div>
              </button>
            )
          })}
          <div className="search-footer muted tiny">
            {query.trim()
              ? `${total.toLocaleString('en-IN')} match(es) · NSE/BSE security master`
              : 'Full NSE ordinary-equity security master (BSE-only importable via CLI)'}
          </div>
        </div>
      ) : null}
    </div>
  )
}
