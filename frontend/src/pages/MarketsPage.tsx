import { ArrowDownRight, ArrowUpRight, ChevronLeft, ChevronRight, RefreshCw, Star } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { DataFreshnessBadge } from '../components/DataFreshnessBadge'
import { Sparkline } from '../components/Sparkline'
import { getMarketsOverview, getMarketsQuotes, listSecurities } from '../services/api'
import type { MarketOverviewResponse, MarketQuote, SecurityListResponse } from '../types'

interface MarketsPageProps {
  navigate: (to: string) => void
  watchlistHas: (sym: string) => boolean
  watchlistToggle: (sym: string) => void
  onNoticeChange?: (notice: string | null) => void
}

const EXPLORER_PAGE_SIZE = 12

function fmtNum(v: number | null | undefined, digits = 2, prefix = ''): string {
  if (v == null || !Number.isFinite(v)) return '—'
  return `${prefix}${v.toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits })}`
}

function fmtCompact(v: number | null | undefined, prefix = ''): string {
  if (v == null || !Number.isFinite(v)) return '—'
  if (v >= 1e12) return `${prefix}${(v / 1e12).toFixed(2)}T`
  if (v >= 1e9) return `${prefix}${(v / 1e9).toFixed(2)}B`
  if (v >= 1e7) return `${prefix}${(v / 1e7).toFixed(2)}Cr`
  if (v >= 1e5) return `${prefix}${(v / 1e5).toFixed(2)}L`
  return `${prefix}${v.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}

function fmtIst(iso: string | null | undefined): string {
  if (!iso) return 'Unavailable'
  try {
    const d = new Date(iso)
    return `${d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', timeZone: 'Asia/Kolkata' })} ${d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' })} IST`
  } catch {
    return iso.slice(0, 16)
  }
}

function pctClass(v: number | null | undefined): 'up' | 'down' | 'flat' {
  if (v == null || v === 0) return 'flat'
  return v > 0 ? 'up' : 'down'
}

export function MarketsPage({
  navigate,
  watchlistHas,
  watchlistToggle,
  onNoticeChange,
}: MarketsPageProps) {
  const [data, setData] = useState<MarketOverviewResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [moverTab, setMoverTab] = useState<'gainers' | 'decliners' | 'active'>('gainers')

  // Paginated Full-Universe Security Explorer state (quotes fetched lazily per visible page ONLY)
  const [query, setQuery] = useState('')
  const [exchange, setExchange] = useState('ALL')
  const [segment, setSegment] = useState('MAINBOARD')
  const [status, setStatus] = useState('active')
  const [onlyWatchlist, setOnlyWatchlist] = useState(false)
  const [cursorStack, setCursorStack] = useState<Array<string | null>>([null])
  const [secList, setSecList] = useState<SecurityListResponse | null>(null)
  const [secLoading, setSecLoading] = useState(true)
  const [pageQuotes, setPageQuotes] = useState<Record<string, MarketQuote>>({})
  const [quotesLoading, setQuotesLoading] = useState(false)

  const currentCursor = cursorStack[cursorStack.length - 1] ?? null

  const load = () => {
    setLoading(true)
    setError('')
    getMarketsOverview()
      .then((res) => {
        setData(res)
        onNoticeChange?.(res.development_notice)
      })
      .catch((e) => {
        setError(e instanceof Error ? e.message : 'Unable to load market overview.')
      })
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (onlyWatchlist) return
    let active = true
    setSecLoading(true)
    const timer = window.setTimeout(() => {
      listSecurities({
        q: query.trim() || undefined,
        exchange,
        segment: segment === 'ALL' ? undefined : segment,
        include_sme: segment === 'ALL' || segment === 'SME',
        listing_status: status,
        limit: EXPLORER_PAGE_SIZE,
        cursor: currentCursor,
      })
        .then((res) => {
          if (active) setSecList(res)
        })
        .catch(() => {
          if (active) setSecList(null)
        })
        .finally(() => {
          if (active) setSecLoading(false)
        })
    }, query ? 200 : 0)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [query, exchange, segment, status, currentCursor, onlyWatchlist])

  // Fetch live dev quotes ONLY for the currently visible page (max 12 symbols)
  useEffect(() => {
    const rows = secList?.items ?? []
    if (!rows.length || onlyWatchlist) return
    const syms = rows
      .filter((s) => s.is_active)
      .map((s) => (s.nse_symbol ? s.nse_symbol : s.bse_symbol ? `${s.bse_symbol}.BO` : ''))
      .filter(Boolean)
      .slice(0, EXPLORER_PAGE_SIZE)
    if (!syms.length) return
    let active = true
    setQuotesLoading(true)
    getMarketsQuotes(syms)
      .then((res) => {
        if (!active) return
        const map: Record<string, MarketQuote> = {}
        res.quotes.forEach((q) => {
          map[q.symbol.toUpperCase()] = q
        })
        setPageQuotes((prev) => ({ ...prev, ...map }))
      })
      .catch(() => {
        // leave quotes unavailable gracefully
      })
      .finally(() => {
        if (active) setQuotesLoading(false)
      })
    return () => {
      active = false
    }
  }, [secList, onlyWatchlist])

  const hasVolume = useMemo(
    () => Boolean(data?.equities.some((q) => q.volume != null && q.volume > 0)),
    [data],
  )

  const moversList = useMemo(() => {
    const valid = (data?.equities ?? []).filter((q) => q.price != null && q.daily_change_pct != null)
    if (moverTab === 'gainers') {
      return [...valid].filter((q) => (q.daily_change_pct ?? 0) >= 0).sort((a, b) => (b.daily_change_pct ?? 0) - (a.daily_change_pct ?? 0))
    }
    if (moverTab === 'decliners') {
      return [...valid].filter((q) => (q.daily_change_pct ?? 0) < 0).sort((a, b) => (a.daily_change_pct ?? 0) - (b.daily_change_pct ?? 0))
    }
    return [...(data?.equities ?? [])].filter((q) => q.volume != null && q.volume > 0).sort((a, b) => (b.volume ?? 0) - (a.volume ?? 0))
  }, [data, moverTab])

  const visibleRows = useMemo(() => {
    const raw = secList?.items ?? []
    if (!onlyWatchlist) return raw
    return raw.filter((s) => watchlistHas(s.nse_symbol || s.bse_symbol || s.security_id))
  }, [secList, onlyWatchlist, watchlistHas])

  const tileStyle = (q: MarketQuote) => {
    const pct = q.daily_change_pct
    if (pct == null) return { background: 'var(--surface-2)', color: 'var(--text-muted)' }
    if (pct > 0) return { background: 'var(--positive-bg)', color: 'var(--positive)' }
    if (pct < 0) return { background: 'var(--negative-bg)', color: 'var(--negative)' }
    return { background: 'var(--surface-2)', color: 'var(--text)' }
  }

  const resetPaging = () => setCursorStack([null])
  const sum = data?.tracked_universe_summary

  return (
    <div className="markets-page">
      <div className="markets-hero">
        <div>
          <p className="eyebrow">INDIAN EQUITY INTELLIGENCE</p>
          <h1>Indian Markets, Decoded.</h1>
          <p>
            Explore equity markets, discover thousands of Indian listed companies and inspect the filing evidence behind financial movements.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-ghost" onClick={load} disabled={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
          <button type="button" className="btn btn-primary" onClick={() => navigate('/portfolio')}>
            Portfolio Builder →
          </button>
        </div>
      </div>

      {error ? (
        <div className="error-box" role="alert">
          <strong>Market overview could not be loaded.</strong> {error}
        </div>
      ) : null}

      {/* 1. Index Strip */}
      <section aria-label="Indian market indices" className="index-strip">
        {loading && !data
          ? [0, 1, 2, 3].map((i) => (
              <div key={i} className="index-card">
                <div className="skeleton" style={{ height: 14, width: '55%' }} />
                <div className="skeleton" style={{ height: 28, width: '75%' }} />
                <div className="skeleton" style={{ height: 28, width: '100%' }} />
              </div>
            ))
          : (data?.indices ?? []).map((idx) => (
              <article key={idx.symbol} className="index-card">
                <div className="index-card-top">
                  <span className="index-name">{idx.name}</span>
                  <DataFreshnessBadge state={idx.freshness} />
                </div>
                {idx.price != null ? (
                  <>
                    <div className="index-price num">{fmtNum(idx.price, 2)}</div>
                    <div className="index-change-row">
                      <span className={`change-pill ${pctClass(idx.daily_change_pct)}`}>
                        {(idx.daily_change_pct ?? 0) > 0 ? (
                          <ArrowUpRight size={12} aria-hidden="true" />
                        ) : (idx.daily_change_pct ?? 0) < 0 ? (
                          <ArrowDownRight size={12} aria-hidden="true" />
                        ) : null}
                        {idx.daily_change_pct != null ? `${idx.daily_change_pct > 0 ? '+' : ''}${idx.daily_change_pct.toFixed(2)}%` : '—'}
                      </span>
                      <Sparkline data={idx.sparkline} positive={(idx.daily_change_pct ?? 0) >= 0} label={`${idx.name} trend`} width={80} height={24} />
                    </div>
                    <div className="tiny muted">
                      Daily: {idx.daily_change != null ? `${idx.daily_change > 0 ? '+' : ''}${fmtNum(idx.daily_change, 2)}` : '—'} · {fmtIst(idx.as_of_ist)}
                    </div>
                  </>
                ) : (
                  <div className="small muted" style={{ padding: '12px 0' }}>
                    Unavailable ({idx.error || 'no data'})
                  </div>
                )}
              </article>
            ))}
      </section>

      {/* 2. Research-Tracked Subset Summary (honestly scoped) */}
      {sum ? (
        <section aria-label="Tracked research subset summary">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, flexWrap: 'wrap', gap: 8 }}>
            <span className="small muted" style={{ fontWeight: 600 }}>
              {sum.label} — research subset only, not full-market breadth
            </span>
            <span className="tiny muted">Latest observation: {fmtIst(sum.latest_as_of_ist)}</span>
          </div>
          <div className="sentiment-bar">
            <div className="sentiment-cell">
              <span>Advancing</span>
              <strong className="num positive">{sum.advancing}</strong>
            </div>
            <div className="sentiment-cell">
              <span>Declining</span>
              <strong className="num negative">{sum.declining}</strong>
            </div>
            <div className="sentiment-cell">
              <span>Unchanged / N/A</span>
              <strong className="num">{sum.unchanged} / {sum.unavailable}</strong>
            </div>
            <div className="sentiment-cell">
              <span>Top Gainer (Subset)</span>
              <strong className="num positive">
                {sum.top_gainer ? `${sum.top_gainer.symbol} +${sum.top_gainer.daily_change_pct?.toFixed(2)}%` : '—'}
              </strong>
            </div>
            <div className="sentiment-cell">
              <span>Top Decliner (Subset)</span>
              <strong className="num negative">
                {sum.top_decliner ? `${sum.top_decliner.symbol} ${sum.top_decliner.daily_change_pct?.toFixed(2)}%` : '—'}
              </strong>
            </div>
          </div>
        </section>
      ) : null}

      {/* 3. Research Subset Movers & Heatmap */}
      <div className="movers-grid">
        <section className="card" style={{ marginBottom: 0 }}>
          <div className="panel-head" style={{ marginBottom: 12 }}>
            <h2>Tracked Movers</h2>
            <div className="filter-pills">
              <button type="button" className={`filter-pill${moverTab === 'gainers' ? ' active' : ''}`} onClick={() => setMoverTab('gainers')}>
                Gainers
              </button>
              <button type="button" className={`filter-pill${moverTab === 'decliners' ? ' active' : ''}`} onClick={() => setMoverTab('decliners')}>
                Decliners
              </button>
              {hasVolume ? (
                <button type="button" className={`filter-pill${moverTab === 'active' ? ' active' : ''}`} onClick={() => setMoverTab('active')}>
                  Volume
                </button>
              ) : null}
            </div>
          </div>
          {moversList.length === 0 ? (
            <p className="muted small">No securities currently match this view.</p>
          ) : (
            moversList.map((q) => (
              <div
                key={q.symbol}
                className="mover-row"
                role="button"
                tabIndex={0}
                onClick={() => navigate(`/equity/${encodeURIComponent(q.symbol)}`)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    navigate(`/equity/${encodeURIComponent(q.symbol)}`)
                  }
                }}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>{q.symbol}</div>
                  <div className="tiny muted" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 180 }}>
                    {q.name}
                  </div>
                </div>
                <Sparkline data={q.sparkline} positive={(q.daily_change_pct ?? 0) >= 0} width={72} height={22} />
                <div style={{ textAlign: 'right' }}>
                  <div className="num" style={{ fontWeight: 600, fontSize: 13 }}>{fmtNum(q.price, 2, '₹')}</div>
                  {moverTab === 'active' ? (
                    <div className="tiny muted num">{fmtCompact(q.volume)}</div>
                  ) : (
                    <div className={`tiny num ${pctClass(q.daily_change_pct) === 'up' ? 'positive' : pctClass(q.daily_change_pct) === 'down' ? 'negative' : 'muted'}`}>
                      {q.daily_change_pct != null ? `${q.daily_change_pct > 0 ? '+' : ''}${q.daily_change_pct.toFixed(2)}%` : '—'}
                    </div>
                  )}
                </div>
              </div>
            ))
          )}
        </section>

        <section className="card" style={{ marginBottom: 0 }}>
          <div className="panel-head" style={{ marginBottom: 12 }}>
            <div>
              <h2>Tracked Universe Heatmap</h2>
              <p className="tiny muted" style={{ margin: '2px 0 0' }}>
                Equal-sized tiles (research-tracked subset) · Colored by daily % change
              </p>
            </div>
            <span className="tiny muted">{fmtIst(sum?.latest_as_of_ist)}</span>
          </div>
          <div className="heatmap-grid">
            {(data?.equities ?? []).map((q) => (
              <button
                key={q.symbol}
                type="button"
                className="heatmap-tile"
                style={tileStyle(q)}
                onClick={() => navigate(`/equity/${encodeURIComponent(q.symbol)}`)}
              >
                <span style={{ fontWeight: 700, fontSize: 13 }}>{q.symbol}</span>
                <span className="num" style={{ fontSize: 15, fontWeight: 600 }}>
                  {q.daily_change_pct != null ? `${q.daily_change_pct > 0 ? '+' : ''}${q.daily_change_pct.toFixed(2)}%` : 'N/A'}
                </span>
                <span className="tiny num" style={{ opacity: 0.85 }}>{fmtNum(q.price, 2, '₹')}</span>
              </button>
            ))}
          </div>
        </section>
      </div>

      {/* 4. Paginated Full Indian Equity Explorer */}
      <section className="card" aria-label="Full Indian equity directory">
        <div className="panel-head">
          <div>
            <h2>Indian Equity Directory</h2>
            <p className="tiny muted" style={{ margin: '2px 0 0' }}>
              Paginated across the full security master · Quotes fetched on-demand for visible rows only {quotesLoading ? '(refreshing quotes…)' : ''}
            </p>
          </div>
          <span className="tag">
            {secList ? `${secList.total_matching.toLocaleString('en-IN')} matching` : '…'}
          </span>
        </div>

        <div className="table-toolbar" style={{ flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <input
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
                resetPaging()
              }}
              placeholder="Search ticker, name, or ISIN…"
              aria-label="Filter equity table"
              style={{ width: 230 }}
            />
            <select value={exchange} onChange={(e) => { setExchange(e.target.value); resetPaging() }} aria-label="Filter by exchange">
              <option value="ALL">All Exchanges</option>
              <option value="NSE">NSE</option>
              <option value="BSE">BSE</option>
              <option value="BOTH">Both</option>
            </select>
            <select value={segment} onChange={(e) => { setSegment(e.target.value); resetPaging() }} aria-label="Filter by segment">
              <option value="MAINBOARD">Mainboard</option>
              <option value="SME">SME</option>
              <option value="ALL">Mainboard + SME</option>
            </select>
            <select value={status} onChange={(e) => { setStatus(e.target.value); resetPaging() }} aria-label="Filter by listing status">
              <option value="active">Active</option>
              <option value="historical">Historical</option>
              <option value="all">All</option>
            </select>
            <button type="button" className={`filter-pill${onlyWatchlist ? ' active' : ''}`} onClick={() => setOnlyWatchlist((v) => !v)}>
              Watchlist only (page)
            </button>
          </div>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={cursorStack.length <= 1 || secLoading}
              onClick={() => setCursorStack((s) => s.slice(0, -1))}
            >
              <ChevronLeft size={14} /> Prev
            </button>
            <span className="tiny muted num">Page {cursorStack.length}</span>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={!secList?.next_cursor || secLoading}
              onClick={() => setCursorStack((s) => [...s, secList?.next_cursor ?? null])}
            >
              Next <ChevronRight size={14} />
            </button>
          </div>
        </div>

        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th style={{ width: 32 }} aria-label="Watchlist" />
                <th>Company</th>
                <th>Exchange</th>
                <th>ISIN</th>
                <th>Sector</th>
                <th className="r">Price</th>
                <th className="r">Daily %</th>
                <th className="r">Trend</th>
                <th>Status / Freshness</th>
              </tr>
            </thead>
            <tbody>
              {secLoading ? (
                <tr><td colSpan={9} className="muted small" style={{ textAlign: 'center', padding: 24 }}>Loading securities…</td></tr>
              ) : visibleRows.length === 0 ? (
                <tr><td colSpan={9} className="muted small" style={{ textAlign: 'center', padding: 24 }}>No equities match the active filters.</td></tr>
              ) : (
                visibleRows.map((sec) => {
                  const sym = sec.nse_symbol || sec.bse_symbol || sec.bse_scrip_code || sec.security_id
                  const q = pageQuotes[sym.toUpperCase()]
                  const starred = watchlistHas(sym)
                  return (
                    <tr
                      key={sec.security_id}
                      className="clickable-row"
                      onClick={() => navigate(`/equity/${encodeURIComponent(sym)}`)}
                    >
                      <td onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          className={`star-btn${starred ? ' starred' : ''}`}
                          aria-label={starred ? `Remove ${sym} from watchlist` : `Add ${sym} to watchlist`}
                          onClick={() => watchlistToggle(sym)}
                        >
                          <Star size={15} fill={starred ? 'currentColor' : 'none'} />
                        </button>
                      </td>
                      <td>
                        <div style={{ fontWeight: 600, display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                          <span>{sec.legal_name}</span>
                          {sec.research_coverage.in_research_corpus ? <span className="pill-subtle">Filings</span> : null}
                          {sec.is_sme ? <span className="tag">SME</span> : null}
                        </div>
                        <div className="tiny muted mono">{sym} · {sec.market_segment}</div>
                      </td>
                      <td><span className="pill-subtle">{sec.exchange}</span></td>
                      <td className="tiny mono muted">{sec.isin || 'N/A'}</td>
                      <td className="small muted">{sec.sector || '—'}</td>
                      <td className="r num" style={{ fontWeight: 600 }}>{fmtNum(q?.price, 2, '₹')}</td>
                      <td className="r">
                        <span className={`change-pill ${pctClass(q?.daily_change_pct)}`}>
                          {q?.daily_change_pct != null ? `${q.daily_change_pct > 0 ? '+' : ''}${q.daily_change_pct.toFixed(2)}%` : '—'}
                        </span>
                      </td>
                      <td className="r">
                        {q?.sparkline?.length ? (
                          <Sparkline data={q.sparkline} positive={(q.daily_change_pct ?? 0) >= 0} width={80} height={22} />
                        ) : (
                          <span className="tiny muted">—</span>
                        )}
                      </td>
                      <td>
                        {q ? <DataFreshnessBadge state={q.freshness} /> : <span className="tag">{sec.listing_status}</span>}
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
