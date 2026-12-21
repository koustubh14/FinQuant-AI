import { Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { listSecurities, searchSecurities } from '../services/api'
import type { SecuritySummary } from '../types'

interface SecuritySelectorProps {
  id?: string
  label?: string
  placeholder?: string
  selectedSymbol?: string | null
  includeSme?: boolean
  includeHistorical?: boolean
  clearOnSelect?: boolean
  onSelect: (security: SecuritySummary) => void
}

export function SecuritySelector({
  id,
  label,
  placeholder = 'Search company name, NSE/BSE symbol, or ISIN…',
  selectedSymbol,
  includeSme = true,
  includeHistorical = false,
  clearOnSelect = false,
  onSelect,
}: SecuritySelectorProps) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [results, setResults] = useState<SecuritySummary[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  const [activeIdx, setActiveIdx] = useState(0)
  const wrapRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const onOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', onOutside)
    return () => document.removeEventListener('mousedown', onOutside)
  }, [])

  useEffect(() => {
    if (!open) return
    const q = query.trim()
    setErr('')
    if (!q) {
      let active = true
      setLoading(true)
      listSecurities({
        exchange: 'ALL',
        listing_status: includeHistorical ? 'all' : 'active',
        include_sme: includeSme,
        limit: 10,
      })
        .then((res) => {
          if (!active) return
          setResults(res.items)
          setTotal(res.total_matching)
          setActiveIdx(0)
        })
        .catch(() => {
          if (active) setErr('Unable to load security master.')
        })
        .finally(() => {
          if (active) setLoading(false)
        })
      return () => {
        active = false
      }
    }

    const timer = window.setTimeout(() => {
      setLoading(true)
      searchSecurities(q, {
        include_sme: includeSme,
        include_historical: includeHistorical,
        limit: 15,
      })
        .then((res) => {
          setResults(res.results)
          setTotal(res.total_matching)
          setActiveIdx(0)
        })
        .catch(() => {
          setResults([])
          setTotal(0)
          setErr('Search request failed.')
        })
        .finally(() => setLoading(false))
    }, 180)
    return () => window.clearTimeout(timer)
  }, [query, open, includeSme, includeHistorical])

  const commit = (sec: SecuritySummary) => {
    onSelect(sec)
    setOpen(false)
    setQuery(clearOnSelect ? '' : sec.nse_symbol || sec.bse_symbol || sec.legal_name)
    inputRef.current?.blur()
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape') {
      setOpen(false)
    } else if (e.key === 'ArrowDown') {
      e.preventDefault()
      setOpen(true)
      setActiveIdx((i) => Math.min(i + 1, Math.max(0, results.length - 1)))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActiveIdx((i) => Math.max(i - 1, 0))
    } else if (e.key === 'Enter' && open && results[activeIdx]) {
      e.preventDefault()
      commit(results[activeIdx])
    }
  }

  return (
    <div ref={wrapRef} style={{ position: 'relative', width: '100%', minWidth: 240 }}>
      {label ? (
        <label htmlFor={id} className="tiny muted" style={{ display: 'block', marginBottom: 4, fontWeight: 600 }}>
          {label}
        </label>
      ) : null}
      <div style={{ position: 'relative' }}>
        <Search
          size={14}
          aria-hidden="true"
          style={{
            position: 'absolute',
            left: 10,
            top: '50%',
            transform: 'translateY(-50%)',
            color: 'var(--text-muted)',
            pointerEvents: 'none',
          }}
        />
        <input
          id={id}
          ref={inputRef}
          type="search"
          value={query}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value)
            setOpen(true)
          }}
          onKeyDown={onKeyDown}
          placeholder={selectedSymbol ? `Selected: ${selectedSymbol} — search to change…` : placeholder}
          aria-expanded={open}
          aria-autocomplete="list"
          style={{ width: '100%', paddingLeft: 32 }}
        />
      </div>

      {open ? (
        <div
          className="search-dropdown"
          role="listbox"
          aria-label={label || 'Security search results'}
          style={{ width: '100%', minWidth: 320, maxWidth: '92vw', maxHeight: 340, overflowY: 'auto', zIndex: 80 }}
        >
          {loading ? <div className="search-empty muted tiny">Searching security master…</div> : null}
          {err ? <div className="search-empty tiny" style={{ color: 'var(--negative)' }}>{err}</div> : null}
          {!loading && !err && results.length === 0 ? (
            <div className="search-empty muted small">
              No matching equities found{query.trim() ? ` for "${query.trim()}"` : ''}.
            </div>
          ) : null}
          {results.map((sec, idx) => {
            const sym = sec.nse_symbol || sec.bse_symbol || sec.bse_scrip_code || sec.security_id
            return (
              <button
                key={sec.security_id}
                type="button"
                role="option"
                aria-selected={idx === activeIdx}
                className={`search-option${idx === activeIdx ? ' active' : ''}`}
                onMouseEnter={() => setActiveIdx(idx)}
                onClick={() => commit(sec)}
                style={{ alignItems: 'flex-start', flexDirection: 'column', gap: 3 }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', width: '100%', gap: 8, alignItems: 'center' }}>
                  <span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    <strong className="mono">{sym}</strong>{' '}
                    <span className="muted small">{sec.legal_name}</span>
                  </span>
                  <div style={{ display: 'flex', gap: 4, flexShrink: 0, alignItems: 'center' }}>
                    <span className="pill-subtle">{sec.exchange}</span>
                    {sec.is_sme ? <span className="tag">SME</span> : null}
                    {sec.research_coverage.in_research_corpus ? (
                      <span className="pill-subtle" style={{ color: 'var(--positive)' }}>Filings</span>
                    ) : null}
                  </div>
                </div>
                <div className="tiny muted mono" style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                  <span>{sec.isin || 'ISIN N/A'}</span>
                  <span>{sec.market_segment}</span>
                  <span>{sec.listing_status.toUpperCase()}</span>
                  {sec.bse_scrip_code ? <span>BSE:{sec.bse_scrip_code}</span> : null}
                  <span>Quotes: dev provider</span>
                </div>
              </button>
            )
          })}
          {!loading ? (
            <div className="search-footer muted tiny">
              {total.toLocaleString('en-IN')} match{total === 1 ? '' : 'es'} in NSE/BSE security master
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
