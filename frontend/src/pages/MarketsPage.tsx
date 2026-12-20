import { ArrowDownRight, ArrowUpDown, ArrowUpRight, RefreshCw, Star } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { DataFreshnessBadge } from '../components/DataFreshnessBadge'
import { Sparkline } from '../components/Sparkline'
import { getMarketsOverview } from '../services/api'
import type { MarketOverviewResponse, MarketQuote } from '../types'

interface MarketsPageProps {
  navigate: (to: string) => void
  watchlistHas: (sym: string) => boolean
  watchlistToggle: (sym: string) => void
  onNoticeChange?: (notice: string | null) => void
}

type SortKey = 'symbol' | 'price' | 'daily_change_pct' | 'return_1w_pct' | 'return_1m_pct' | 'return_3m_pct' | 'volume'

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
  const [query, setQuery] = useState('')
  const [sector, setSector] = useState('ALL')
  const [onlyWatchlist, setOnlyWatchlist] = useState(false)
  const [dirFilter, setDirFilter] = useState<'all' | 'up' | 'down'>('all')
  const [sortKey, setSortKey] = useState<SortKey>('daily_change_pct')
  const [sortAsc, setSortAsc] = useState(false)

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

  const sectors = useMemo(() => {
    const s = new Set<string>()
    data?.equities.forEach((q) => {
      if (q.sector) s.add(q.sector)
    })
    return ['ALL', ...Array.from(s).sort()]
  }, [data])

  const hasMarketCap = useMemo(
    () => Boolean(data?.equities.some((q) => q.market_cap != null && q.market_cap > 0)),
    [data],
  )
  const hasVolume = useMemo(
    () => Boolean(data?.equities.some((q) => q.volume != null && q.volume > 0)),
    [data],
  )

  const filteredEquities = useMemo(() => {
    let rows = data?.equities ?? []
    const q = query.trim().toLowerCase()
    if (q) {
      rows = rows.filter(
        (r) =>
          r.symbol.toLowerCase().includes(q) ||
          r.name.toLowerCase().includes(q) ||
          (r.sector || '').toLowerCase().includes(q),
      )
    }
    if (sector !== 'ALL') rows = rows.filter((r) => r.sector === sector)
    if (onlyWatchlist) rows = rows.filter((r) => watchlistHas(r.symbol))
    if (dirFilter === 'up') rows = rows.filter((r) => (r.daily_change_pct ?? 0) > 0)
    if (dirFilter === 'down') rows = rows.filter((r) => (r.daily_change_pct ?? 0) < 0)

    const copy = [...rows]
    copy.sort((a, b) => {
      const av = a[sortKey]
      const bv = b[sortKey]
      if (sortKey === 'symbol') {
        return sortAsc ? a.symbol.localeCompare(b.symbol) : b.symbol.localeCompare(a.symbol)
      }
      const an = av == null ? -Infinity : Number(av)
      const bn = bv == null ? -Infinity : Number(bv)
      return sortAsc ? an - bn : bn - an
    })
    return copy
  }, [data, query, sector, onlyWatchlist, dirFilter, sortKey, sortAsc, watchlistHas])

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

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) setSortAsc((v) => !v)
    else {
      setSortKey(key)
      setSortAsc(key === 'symbol')
    }
  }

  const tileStyle = (q: MarketQuote) => {
    const pct = q.daily_change_pct
    if (pct == null) return { background: 'var(--surface-2)', color: 'var(--text-muted)' }
    if (pct > 0) return { background: 'var(--positive-bg)', color: 'var(--positive)' }
    if (pct < 0) return { background: 'var(--negative-bg)', color: 'var(--negative)' }
    return { background: 'var(--surface-2)', color: 'var(--text)' }
  }

  const sum = data?.tracked_universe_summary

  return (
    <div className="markets-page">
      <div className="markets-hero">
        <div>
          <p className="eyebrow">INDIAN EQUITY INTELLIGENCE</p>
          <h1>Indian Markets, Decoded.</h1>
          <p>
            Explore equity markets, track company performance and discover the evidence behind financial movements.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-ghost" onClick={load} disabled={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
          <button type="button" className="btn btn-primary" onClick={() => navigate('/research')}>
            Filings to Insight →
          </button>
        </div>
      </div>

      {error ? (
        <div className="error-box" role="alert">
          <strong>Market overview could not be loaded.</strong> {error}
        </div>
      ) : null}

      {data && data.partial_failures.length > 0 ? (
        <div className="card" style={{ borderColor: 'var(--warning-border)', background: 'var(--warning-bg)', padding: '10px 14px' }}>
          <span className="small" style={{ color: 'var(--warning)' }}>
            Partial data notice: {data.partial_failures.length} symbol(s) unavailable (
            {data.partial_failures.map((f) => f.symbol).join(', ')}). Remaining quotes rendered normally.
          </span>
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

      {/* 2. Tracked-Universe Summary */}
      {sum ? (
        <section aria-label="Tracked universe summary">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, flexWrap: 'wrap', gap: 8 }}>
            <span className="small muted" style={{ fontWeight: 600 }}>
              {sum.label} — does not represent the entire NSE/BSE market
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
              <span>Top Gainer (Tracked)</span>
              <strong className="num positive">
                {sum.top_gainer ? `${sum.top_gainer.symbol} +${sum.top_gainer.daily_change_pct?.toFixed(2)}%` : '—'}
              </strong>
            </div>
            <div className="sentiment-cell">
              <span>Top Decliner (Tracked)</span>
              <strong className="num negative">
                {sum.top_decliner ? `${sum.top_decliner.symbol} ${sum.top_decliner.daily_change_pct?.toFixed(2)}%` : '—'}
              </strong>
            </div>
          </div>
        </section>
      ) : null}

      {/* 3. Movers & Heatmap Side-by-Side */}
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
                Equal-sized tiles (no invented market-cap weights) · Colored by daily % change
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
          <div className="tiny muted" style={{ display: 'flex', gap: 14, marginTop: 12, flexWrap: 'wrap' }}>
            <span>■ Positive daily change</span>
            <span>■ Negative daily change</span>
            <span>■ Unavailable / flat</span>
          </div>
        </section>
      </div>

      {/* 4. Interactive Equity Table */}
      <section className="card" aria-label="Interactive tracked equity table">
        <div className="panel-head">
          <div>
            <h2>Tracked Equities</h2>
            <p className="tiny muted" style={{ margin: '2px 0 0' }}>
              Click any company to open its full Equity Profile, financials, filings &amp; quantitative diagnostics.
            </p>
          </div>
          <span className="tag">{filteredEquities.length} shown</span>
        </div>

        <div className="table-toolbar">
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter ticker or company…"
              aria-label="Filter equity table"
              style={{ width: 210 }}
            />
            <select value={sector} onChange={(e) => setSector(e.target.value)} aria-label="Filter by sector">
              {sectors.map((s) => (
                <option key={s} value={s}>
                  {s === 'ALL' ? 'All sectors' : s}
                </option>
              ))}
            </select>
          </div>
          <div className="filter-pills">
            <button type="button" className={`filter-pill${dirFilter === 'all' ? ' active' : ''}`} onClick={() => setDirFilter('all')}>All</button>
            <button type="button" className={`filter-pill${dirFilter === 'up' ? ' active' : ''}`} onClick={() => setDirFilter('up')}>Gainers</button>
            <button type="button" className={`filter-pill${dirFilter === 'down' ? ' active' : ''}`} onClick={() => setDirFilter('down')}>Decliners</button>
            <button type="button" className={`filter-pill${onlyWatchlist ? ' active' : ''}`} onClick={() => setOnlyWatchlist((v) => !v)}>
              Watchlist only
            </button>
          </div>
        </div>

        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th style={{ width: 32 }} aria-label="Watchlist" />
                <th>
                  <button type="button" className="sort-btn" onClick={() => toggleSort('symbol')}>
                    Company <ArrowUpDown size={11} />
                  </button>
                </th>
                <th>Sector</th>
                <th className="r">
                  <button type="button" className="sort-btn" onClick={() => toggleSort('price')}>
                    Price <ArrowUpDown size={11} />
                  </button>
                </th>
                <th className="r">Daily</th>
                <th className="r">
                  <button type="button" className="sort-btn" onClick={() => toggleSort('daily_change_pct')}>
                    Daily % <ArrowUpDown size={11} />
                  </button>
                </th>
                <th className="r">
                  <button type="button" className="sort-btn" onClick={() => toggleSort('return_1w_pct')}>
                    1W % <ArrowUpDown size={11} />
                  </button>
                </th>
                <th className="r">
                  <button type="button" className="sort-btn" onClick={() => toggleSort('return_1m_pct')}>
                    1M % <ArrowUpDown size={11} />
                  </button>
                </th>
                <th className="r">
                  <button type="button" className="sort-btn" onClick={() => toggleSort('return_3m_pct')}>
                    3M % <ArrowUpDown size={11} />
                  </button>
                </th>
                {hasMarketCap ? <th className="r">Mkt Cap</th> : null}
                {hasVolume ? (
                  <th className="r">
                    <button type="button" className="sort-btn" onClick={() => toggleSort('volume')}>
                      Volume <ArrowUpDown size={11} />
                    </button>
                  </th>
                ) : null}
                <th className="r">Trend</th>
                <th>Freshness</th>
              </tr>
            </thead>
            <tbody>
              {filteredEquities.length === 0 ? (
                <tr>
                  <td colSpan={13} className="muted small" style={{ textAlign: 'center', padding: 24 }}>
                    No equities match the active filters.
                  </td>
                </tr>
              ) : (
                filteredEquities.map((q) => {
                  const starred = watchlistHas(q.symbol)
                  return (
                    <tr
                      key={q.symbol}
                      className="clickable-row"
                      onClick={() => navigate(`/equity/${encodeURIComponent(q.symbol)}`)}
                    >
                      <td onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          className={`star-btn${starred ? ' starred' : ''}`}
                          aria-label={starred ? `Remove ${q.symbol} from watchlist` : `Add ${q.symbol} to watchlist`}
                          onClick={() => watchlistToggle(q.symbol)}
                        >
                          <Star size={15} fill={starred ? 'currentColor' : 'none'} />
                        </button>
                      </td>
                      <td>
                        <div style={{ fontWeight: 600 }}>{q.name}</div>
                        <div className="tiny muted mono">{q.symbol} · {q.exchange}</div>
                      </td>
                      <td className="small muted">{q.sector || '—'}</td>
                      <td className="r num" style={{ fontWeight: 600 }}>{fmtNum(q.price, 2, '₹')}</td>
                      <td className={`r num ${pctClass(q.daily_change) === 'up' ? 'positive' : pctClass(q.daily_change) === 'down' ? 'negative' : 'muted'}`}>
                        {q.daily_change != null ? `${q.daily_change > 0 ? '+' : ''}${fmtNum(q.daily_change, 2)}` : '—'}
                      </td>
                      <td className="r">
                        <span className={`change-pill ${pctClass(q.daily_change_pct)}`}>
                          {q.daily_change_pct != null ? `${q.daily_change_pct > 0 ? '+' : ''}${q.daily_change_pct.toFixed(2)}%` : '—'}
                        </span>
                      </td>
                      <td className={`r num ${pctClass(q.return_1w_pct) === 'up' ? 'positive' : pctClass(q.return_1w_pct) === 'down' ? 'negative' : 'muted'}`}>
                        {q.return_1w_pct != null ? `${q.return_1w_pct > 0 ? '+' : ''}${q.return_1w_pct.toFixed(2)}%` : '—'}
                      </td>
                      <td className={`r num ${pctClass(q.return_1m_pct) === 'up' ? 'positive' : pctClass(q.return_1m_pct) === 'down' ? 'negative' : 'muted'}`}>
                        {q.return_1m_pct != null ? `${q.return_1m_pct > 0 ? '+' : ''}${q.return_1m_pct.toFixed(2)}%` : '—'}
                      </td>
                      <td className={`r num ${pctClass(q.return_3m_pct) === 'up' ? 'positive' : pctClass(q.return_3m_pct) === 'down' ? 'negative' : 'muted'}`}>
                        {q.return_3m_pct != null ? `${q.return_3m_pct > 0 ? '+' : ''}${q.return_3m_pct.toFixed(2)}%` : '—'}
                      </td>
                      {hasMarketCap ? <td className="r num small muted">{fmtCompact(q.market_cap, '₹')}</td> : null}
                      {hasVolume ? <td className="r num small muted">{fmtCompact(q.volume)}</td> : null}
                      <td className="r">
                        <Sparkline data={q.sparkline} positive={(q.daily_change_pct ?? 0) >= 0} width={84} height={24} />
                      </td>
                      <td><DataFreshnessBadge state={q.freshness} /></td>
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
