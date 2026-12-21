import { ArrowRight, ChevronLeft, ChevronRight, FileText, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { getPlatformDashboardSummary, getSecurityStats, listSecurities } from '../services/api'
import type { DashboardSummaryResponse, SecurityListResponse, SecurityStatsResponse } from '../types'

const PAGE_SIZE = 24

export function DiscoverPage({ navigate }: { navigate: (to: string) => void }) {
  const [summary, setSummary] = useState<DashboardSummaryResponse | null>(null)
  const [stats, setStats] = useState<SecurityStatsResponse | null>(null)
  const [dir, setDir] = useState<SecurityListResponse | null>(null)

  const [query, setQuery] = useState('')
  const [exchange, setExchange] = useState('ALL')
  const [segment, setSegment] = useState('MAINBOARD')
  const [status, setStatus] = useState('active')
  const [cursorStack, setCursorStack] = useState<Array<string | null>>([null])
  const [loadingDir, setLoadingDir] = useState(true)
  const [error, setError] = useState('')

  const currentCursor = cursorStack[cursorStack.length - 1] ?? null

  useEffect(() => {
    getPlatformDashboardSummary()
      .then(setSummary)
      .catch((e) => setError(e instanceof Error ? e.message : 'Unable to load issuer registry.'))
    getSecurityStats().then(setStats).catch(() => setStats(null))
  }, [])

  useEffect(() => {
    let active = true
    setLoadingDir(true)
    const timer = window.setTimeout(() => {
      listSecurities({
        q: query.trim() || undefined,
        exchange,
        segment: segment === 'ALL' ? undefined : segment,
        include_sme: segment === 'ALL' || segment === 'SME',
        listing_status: status,
        limit: PAGE_SIZE,
        cursor: currentCursor,
      })
        .then((res) => {
          if (active) setDir(res)
        })
        .catch(() => {
          if (active) setDir(null)
        })
        .finally(() => {
          if (active) setLoadingDir(false)
        })
    }, query ? 180 : 0)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [query, exchange, segment, status, currentCursor])

  const resetPaging = () => setCursorStack([null])

  return (
    <div>
      <div className="markets-hero">
        <div>
          <p className="eyebrow">DISCOVER INDIAN EQUITIES</p>
          <h1>Security Master &amp; Research Coverage</h1>
          <p>
            Browse the verified Indian exchange security master alongside FinQuant&apos;s deep filing-indexed research corpus.
            Listing availability, market-data availability, and filing/financial indexing are tracked separately.
          </p>
        </div>
      </div>

      {/* Dynamic Coverage Stats Banner */}
      {stats ? (
        <section className="sentiment-bar" aria-label="Security master coverage stats" style={{ marginBottom: 14 }}>
          <div className="sentiment-cell">
            <span>Active Ordinary Equities</span>
            <strong className="num">{stats.active_ordinary_equities.toLocaleString('en-IN')}</strong>
          </div>
          <div className="sentiment-cell">
            <span>Mainboard / SME</span>
            <strong className="num">{stats.mainboard_count.toLocaleString('en-IN')} / {stats.sme_count.toLocaleString('en-IN')}</strong>
          </div>
          <div className="sentiment-cell">
            <span>NSE / BSE / Dual</span>
            <strong className="num">{stats.nse_only_count.toLocaleString('en-IN')} / {stats.bse_only_count.toLocaleString('en-IN')} / {stats.dual_listed_count.toLocaleString('en-IN')}</strong>
          </div>
          <div className="sentiment-cell">
            <span>Filings / Facts Indexed</span>
            <strong className="num">{stats.filings_indexed_issuers} / {stats.facts_indexed_issuers}</strong>
          </div>
          <div className="sentiment-cell">
            <span>Last Master Sync</span>
            <strong className="num small">{stats.last_synced_at.slice(0, 10)}{stats.is_stale ? ' (STALE)' : ''}</strong>
          </div>
        </section>
      ) : null}

      {stats && stats.bse_listed_count === 0 ? (
        <div className="card" style={{ borderColor: 'var(--warning-border)', background: 'var(--warning-bg)', padding: '9px 14px', marginBottom: 14 }}>
          <span className="tiny" style={{ color: 'var(--warning)' }}>
            BSE-only equities are not yet included: automated BSE scrip endpoint returned HTTP 403 (access controls respected).
            Supply an authorized local CSV to <code>scripts/sync_security_master.py --bse-csv</code> to merge BSE-only and dual-listed scrip codes.
          </span>
        </div>
      ) : null}

      {/* Paginated Full Security Directory */}
      <section className="card" style={{ marginBottom: 20 }}>
        <div className="panel-head" style={{ marginBottom: 12 }}>
          <div>
            <h2>Full Exchange Security Directory</h2>
            <p className="tiny muted" style={{ margin: '2px 0 0' }}>
              Server-side paginated discovery · Non-ordinary instruments (ETFs, REITs, InvITs, debt, SGBs, rights) excluded by default
            </p>
          </div>
          <span className="tag">{dir ? `${dir.total_matching.toLocaleString('en-IN')} securities` : '…'}</span>
        </div>

        <div className="table-toolbar" style={{ flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', flex: '1 1 320px' }}>
            <div style={{ position: 'relative', flex: '1 1 240px', maxWidth: 360 }}>
              <Search size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
              <input
                type="search"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value)
                  resetPaging()
                }}
                placeholder="Search name, ticker, or ISIN…"
                aria-label="Discover search"
                style={{ width: '100%', paddingLeft: 32 }}
              />
            </div>
            <select value={exchange} onChange={(e) => { setExchange(e.target.value); resetPaging() }} aria-label="Exchange filter">
              <option value="ALL">All Exchanges</option>
              <option value="NSE">NSE</option>
              <option value="BSE">BSE</option>
              <option value="BOTH">Both (Dual-listed)</option>
            </select>
            <select value={segment} onChange={(e) => { setSegment(e.target.value); resetPaging() }} aria-label="Segment filter">
              <option value="MAINBOARD">Mainboard</option>
              <option value="SME">SME</option>
              <option value="ALL">Mainboard + SME</option>
            </select>
            <select value={status} onChange={(e) => { setStatus(e.target.value); resetPaging() }} aria-label="Listing status filter">
              <option value="active">Active</option>
              <option value="suspended">Suspended</option>
              <option value="historical">Historical / Delisted</option>
              <option value="all">All Statuses</option>
            </select>
          </div>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={cursorStack.length <= 1 || loadingDir}
              onClick={() => setCursorStack((s) => s.slice(0, -1))}
            >
              <ChevronLeft size={14} /> Prev
            </button>
            <span className="tiny muted num">Page {cursorStack.length}</span>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={!dir?.next_cursor || loadingDir}
              onClick={() => setCursorStack((s) => [...s, dir?.next_cursor ?? null])}
            >
              Next <ChevronRight size={14} />
            </button>
          </div>
        </div>

        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Company</th>
                <th>Exchange</th>
                <th>Segment</th>
                <th>ISIN</th>
                <th>Status</th>
                <th>Research Coverage</th>
                <th className="r">Action</th>
              </tr>
            </thead>
            <tbody>
              {loadingDir ? (
                <tr><td colSpan={7} className="muted small" style={{ textAlign: 'center', padding: 20 }}>Loading security master…</td></tr>
              ) : (dir?.items ?? []).length === 0 ? (
                <tr><td colSpan={7} className="muted small" style={{ textAlign: 'center', padding: 20 }}>No securities match these filters.</td></tr>
              ) : (
                (dir?.items ?? []).map((sec) => {
                  const sym = sec.nse_symbol || sec.bse_symbol || sec.bse_scrip_code || sec.security_id
                  const cov = sec.research_coverage
                  return (
                    <tr key={sec.security_id} className="clickable-row" onClick={() => navigate(`/equity/${encodeURIComponent(sym)}`)}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{sec.legal_name}</div>
                        <div className="tiny muted mono">{sym}{sec.bse_scrip_code ? ` · BSE:${sec.bse_scrip_code}` : ''}{sec.sector ? ` · ${sec.sector}` : ''}</div>
                      </td>
                      <td><span className="pill-subtle">{sec.exchange}</span></td>
                      <td className="tiny muted">{sec.market_segment}</td>
                      <td className="tiny mono muted">{sec.isin || 'N/A'}</td>
                      <td><span className="tag">{sec.listing_status}</span></td>
                      <td>
                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                          <span className="tiny muted">Listing</span>
                          {cov.filings_extracted > 0 ? <span className="pill-subtle">Filings ({cov.filings_extracted})</span> : null}
                          {cov.facts_extracted > 0 ? <span className="pill-subtle">Financials ({cov.facts_extracted})</span> : null}
                          {!cov.in_research_corpus ? <span className="tiny muted">· Not yet indexed</span> : null}
                        </div>
                      </td>
                      <td className="r">
                        <button type="button" className="btn btn-ghost" style={{ padding: '4px 10px', fontSize: 12 }}>
                          Profile →
                        </button>
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Deep Research Coverage Cards */}
      <div style={{ marginBottom: 10 }}>
        <p className="eyebrow">DEEP FILING &amp; FINANCIAL RESEARCH CORPUS</p>
        <h2 style={{ margin: '2px 0 8px' }}>Indexed Canonical Issuers</h2>
      </div>
      {error ? <div className="error-box" role="alert">{error}</div> : null}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: 16 }}>
        {(summary?.companies ?? []).map((co) => (
          <article key={co.company_id} className="card" style={{ marginBottom: 0, display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
              <div>
                <h2 style={{ margin: 0, fontSize: 16 }}>{co.legal_issuer}</h2>
                <div className="tiny muted mono">{co.ticker} · {co.sector}</div>
              </div>
              <span className="tag">{co.is_active ? 'Active' : 'Historical'}</span>
            </div>
            <div className="small muted" style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              <span><FileText size={12} style={{ verticalAlign: 'middle' }} /> {co.filings_extracted}/{co.filings_registered} filings</span>
              <span>{co.facts_extracted} facts ({co.human_verified_facts} human-verified)</span>
            </div>
            <div className="tiny muted">
              Basis: {co.accounting_origins.join(', ') || 'No filings indexed yet'}
            </div>
            {co.missing_data_notices.length > 0 ? (
              <div className="tiny" style={{ color: 'var(--warning)' }}>
                {co.missing_data_notices[0]}
              </div>
            ) : null}
            <div style={{ marginTop: 'auto', display: 'flex', gap: 8 }}>
              <button type="button" className="btn btn-primary" onClick={() => navigate(`/equity/${encodeURIComponent(co.ticker)}`)}>
                Open Profile <ArrowRight size={13} />
              </button>
              <button type="button" className="btn btn-ghost" onClick={() => navigate(`/research?ticker=${encodeURIComponent(co.ticker)}`)}>
                Research
              </button>
            </div>
          </article>
        ))}
      </div>
    </div>
  )
}
