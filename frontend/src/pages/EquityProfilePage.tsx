import { ArrowLeft, ExternalLink, Star } from 'lucide-react'
import { useEffect, useState } from 'react'
import { DataFreshnessBadge } from '../components/DataFreshnessBadge'
import { PriceChart } from '../components/PriceChart'
import {
  getFinancialCoverage,
  getFinancialMetrics,
  getFinancialStatement,
  getIndiaDocuments,
  getMarketsHistory,
  getMarketsQuotes,
  getPlatformCompanyOverview,
  getSecurityBySymbol,
  searchIndiaFilings,
} from '../services/api'
import type {
  CompanyOverviewResponse,
  FinancialCoverageResponse,
  FinancialMetricsResponse,
  FinancialStatementResponse,
  HistoryRange,
  IndiaDocument,
  IndiaEvidenceItem,
  MarketHistoryResponse,
  MarketQuote,
  SecuritySummary,
} from '../types'
import { safeUrl } from '../utils'

type ProfileTab = 'overview' | 'technicals' | 'financials' | 'filings' | 'quant' | 'risk' | 'news'
const RANGES: HistoryRange[] = ['1W', '1M', '3M', '6M', '1Y', '3Y', '5Y']

interface EquityProfilePageProps {
  ticker: string
  navigate: (to: string) => void
  watchlistHas: (sym: string) => boolean
  watchlistToggle: (sym: string) => void
}

function fmtNum(v: number | null | undefined, digits = 2, prefix = ''): string {
  if (v == null || !Number.isFinite(v)) return '—'
  return `${prefix}${v.toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits })}`
}

export function EquityProfilePage({
  ticker,
  navigate,
  watchlistHas,
  watchlistToggle,
}: EquityProfilePageProps) {
  const sym = ticker.toUpperCase()
  const [quote, setQuote] = useState<MarketQuote | null>(null)
  const [security, setSecurity] = useState<SecuritySummary | null>(null)
  const [overview, setOverview] = useState<CompanyOverviewResponse | null>(null)
  const [range, setRange] = useState<HistoryRange>('3M')
  const [history, setHistory] = useState<MarketHistoryResponse | null>(null)
  const [histLoading, setHistLoading] = useState(true)
  const [tab, setTab] = useState<ProfileTab>('overview')

  // Lazily loaded per-tab states
  const [finCov, setFinCov] = useState<FinancialCoverageResponse | null>(null)
  const [finStmt, setFinStmt] = useState<FinancialStatementResponse | null>(null)
  const [finMetrics, setFinMetrics] = useState<FinancialMetricsResponse | null>(null)
  const [finLoaded, setFinLoaded] = useState(false)

  const [docs, setDocs] = useState<IndiaDocument[]>([])
  const [docsLoaded, setDocsLoaded] = useState(false)
  const [evQuery, setEvQuery] = useState('')
  const [evResults, setEvResults] = useState<IndiaEvidenceItem[]>([])
  const [evLoading, setEvLoading] = useState(false)

  useEffect(() => {
    setFinLoaded(false)
    setDocsLoaded(false)
    setFinCov(null)
    setFinStmt(null)
    setFinMetrics(null)
    setDocs([])
    setEvResults([])
    setTab('overview')

    getSecurityBySymbol(sym)
      .then((sec) => {
        setSecurity(sec)
        if (sec.research_coverage.company_id) {
          getPlatformCompanyOverview(sym)
            .then(setOverview)
            .catch(() => setOverview(null))
        } else {
          setOverview(null)
        }
      })
      .catch(() => {
        setSecurity(null)
        setOverview(null)
      })
    getMarketsQuotes([sym])
      .then((res) => setQuote(res.quotes[0] ?? null))
      .catch(() => setQuote(null))
  }, [sym])

  useEffect(() => {
    let active = true
    setHistLoading(true)
    getMarketsHistory(sym, range)
      .then((res) => {
        if (active) setHistory(res)
      })
      .catch(() => {
        if (active) setHistory(null)
      })
      .finally(() => {
        if (active) setHistLoading(false)
      })
    return () => {
      active = false
    }
  }, [sym, range])

  useEffect(() => {
    if (tab === 'financials' && !finLoaded) {
      setFinLoaded(true)
      Promise.allSettled([
        getFinancialCoverage(sym),
        getFinancialStatement(sym, sym === 'HDFCBANK' ? 'banking' : 'income_statement', 'consolidated', false),
        getFinancialMetrics(sym, 'FY2025-26', 'FY2024-25', 'consolidated'),
      ]).then(([cov, stmt, met]) => {
        if (cov.status === 'fulfilled') setFinCov(cov.value)
        if (stmt.status === 'fulfilled') setFinStmt(stmt.value)
        if (met.status === 'fulfilled') setFinMetrics(met.value)
      })
    }
    if (tab === 'filings' && !docsLoaded) {
      setDocsLoaded(true)
      getIndiaDocuments(sym)
        .then((res) => setDocs(res.documents))
        .catch(() => setDocs([]))
    }
  }, [tab, sym, finLoaded, docsLoaded])

  const onSearchEvidence = (e: React.FormEvent) => {
    e.preventDefault()
    if (!evQuery.trim()) return
    setEvLoading(true)
    searchIndiaFilings({ query: evQuery.trim(), ticker: sym, strategy: 'bm25', top_k: 5 })
      .then((res) => setEvResults(res.results))
      .catch(() => setEvResults([]))
      .finally(() => setEvLoading(false))
  }

  const pts = history?.points ?? []
  const sma20 =
    pts.length >= 20
      ? pts.slice(-20).reduce((s, p) => s + p.close, 0) / 20
      : null
  const sma50 =
    pts.length >= 50
      ? pts.slice(-50).reduce((s, p) => s + p.close, 0) / 50
      : null

  const starred = watchlistHas(sym)
  const irUrl = safeUrl(quote?.official_ir_url ?? null)

  return (
    <div>
      <button type="button" className="btn btn-ghost" style={{ marginBottom: 14 }} onClick={() => navigate('/')}>
        <ArrowLeft size={14} /> Back to Markets
      </button>

      {/* Header */}
      <section className="card">
        <div className="profile-head">
          <div>
            <p className="eyebrow">
              {security?.exchange || overview?.context.exchange || quote?.exchange || 'NSE'}
              {security?.market_segment ? ` · ${security.market_segment}` : ''}
              {' · '}
              {overview?.sector || security?.sector || quote?.sector || 'Ordinary Equity'}
            </p>
            <h1>
              {overview?.context.legal_issuer || security?.legal_name || quote?.name || sym}{' '}
              <span className="tag mono">{sym}</span>
              {security?.is_sme ? <span className="tag" style={{ marginLeft: 6 }}>SME</span> : null}
            </h1>
            <div className="small muted" style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center', marginTop: 4 }}>
              <span>ISIN: <code className="mono">{overview?.context.isin || security?.isin || quote?.isin || 'N/A'}</code></span>
              {security?.listing_date ? <span>Listed: {security.listing_date}</span> : null}
              {security?.face_value != null ? <span>FV: ₹{security.face_value}</span> : null}
              <span>Status: <strong>{(security?.listing_status || 'active').toUpperCase()}</strong></span>
              <span>{overview?.industry || security?.industry || quote?.industry || ''}</span>
              {irUrl ? (
                <a href={irUrl} target="_blank" rel="noreferrer" style={{ color: 'var(--accent)', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                  Investor Relations <ExternalLink size={12} />
                </a>
              ) : null}
            </div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
              {security ? <span className="pill-subtle">Market Listing Available</span> : null}
              <span className="pill-subtle">{quote?.price != null ? 'Market Data Available (Dev)' : 'Market Data Unavailable'}</span>
              <span className="pill-subtle">
                {security?.research_coverage.facts_extracted
                  ? `Financials Indexed (${security.research_coverage.facts_extracted})`
                  : 'Financial Statements Not Yet Indexed'}
              </span>
              <span className="pill-subtle">
                {security?.research_coverage.filings_extracted
                  ? `Filings Indexed (${security.research_coverage.filings_extracted})`
                  : 'Filing Research Not Yet Indexed'}
              </span>
            </div>
          </div>

          <div className="profile-price-block">
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', alignItems: 'center', marginBottom: 4 }}>
              <DataFreshnessBadge state={quote?.freshness || history?.freshness || 'Unavailable'} />
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => watchlistToggle(sym)}
                aria-label={starred ? 'Remove from watchlist' : 'Add to watchlist'}
              >
                <Star size={14} fill={starred ? '#EAB308' : 'none'} color={starred ? '#EAB308' : 'currentColor'} />
                {starred ? 'Watchlisted' : 'Watchlist'}
              </button>
            </div>
            <div className="profile-price num">{fmtNum(quote?.price ?? (pts.length ? pts[pts.length - 1].close : null), 2, quote?.currency === 'USD' ? '$' : '₹')}</div>
            <div className={`small num ${(quote?.daily_change_pct ?? 0) > 0 ? 'positive' : (quote?.daily_change_pct ?? 0) < 0 ? 'negative' : 'muted'}`}>
              Daily: {quote?.daily_change != null ? `${quote.daily_change > 0 ? '+' : ''}${fmtNum(quote.daily_change, 2)}` : '—'} (
              {quote?.daily_change_pct != null ? `${quote.daily_change_pct > 0 ? '+' : ''}${quote.daily_change_pct.toFixed(2)}%` : '—'})
            </div>
          </div>
        </div>

        {(overview?.missing_data_notices ?? []).length > 0 ? (
          <div style={{ marginTop: 12, padding: '8px 12px', borderRadius: 6, background: 'var(--warning-bg)', border: '1px solid var(--warning-border)', color: 'var(--warning)' }} className="small">
            {overview!.missing_data_notices.map((n, i) => (
              <div key={i}>• {n}</div>
            ))}
          </div>
        ) : null}
      </section>

      {/* Interactive Price Chart */}
      <section className="card">
        <div className="panel-head">
          <div>
            <h2>Historical Price &amp; Volume</h2>
            <p className="tiny muted" style={{ margin: '2px 0 0' }}>
              Daily interval (1d) · No intraday 1D data claimed · Source: {history?.provider || 'provider'}
            </p>
          </div>
          <div className="range-group" role="group" aria-label="Chart range">
            {RANGES.map((rk) => (
              <button
                key={rk}
                type="button"
                className={`range-btn${range === rk ? ' active' : ''}`}
                onClick={() => setRange(rk)}
              >
                {rk}
              </button>
            ))}
          </div>
        </div>
        {histLoading ? (
          <div className="skeleton" style={{ height: 280 }} />
        ) : (
          <PriceChart points={pts} currency={history?.currency || quote?.currency || 'INR'} />
        )}
        {(history?.warnings ?? []).map((w, i) => (
          <div key={i} className="tiny" style={{ color: 'var(--warning)', marginTop: 6 }}>{w}</div>
        ))}
      </section>

      {/* Tabs */}
      <div className="tab-bar" role="tablist" aria-label="Equity profile sections">
        {(
          [
            ['overview', 'Overview'],
            ['technicals', 'Price & Technicals'],
            ['financials', 'Financials'],
            ['filings', 'Filings & Evidence'],
            ['quant', 'Quant Research'],
            ['risk', 'Risk'],
            ['news', 'News & Events'],
          ] as Array<[ProfileTab, string]>
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={tab === k}
            className={`tab-btn${tab === k ? ' active' : ''}`}
            onClick={() => setTab(k)}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'overview' ? (
        <section className="card">
          <h2 className="section-title" style={{ marginBottom: 12 }}>Coverage &amp; Key Metrics</h2>
          <div className="metrics-grid">
            <div className="metric"><span>1-Week Return</span><strong className={quote?.return_1w_pct != null && quote.return_1w_pct >= 0 ? 'positive' : 'negative'}>{quote?.return_1w_pct != null ? `${quote.return_1w_pct > 0 ? '+' : ''}${quote.return_1w_pct.toFixed(2)}%` : '—'}</strong></div>
            <div className="metric"><span>1-Month Return</span><strong className={quote?.return_1m_pct != null && quote.return_1m_pct >= 0 ? 'positive' : 'negative'}>{quote?.return_1m_pct != null ? `${quote.return_1m_pct > 0 ? '+' : ''}${quote.return_1m_pct.toFixed(2)}%` : '—'}</strong></div>
            <div className="metric"><span>3-Month Return</span><strong className={quote?.return_3m_pct != null && quote.return_3m_pct >= 0 ? 'positive' : 'negative'}>{quote?.return_3m_pct != null ? `${quote.return_3m_pct > 0 ? '+' : ''}${quote.return_3m_pct.toFixed(2)}%` : '—'}</strong></div>
            <div className="metric"><span>Indexed Filings</span><strong>{overview ? `${overview.available_filings_count}/${overview.total_manifest_filings}` : '—'}</strong></div>
          </div>
          {overview ? (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
              {overview.capabilities.map((cap) => (
                <div key={cap.module} style={{ border: '1px solid var(--border)', borderRadius: 6, padding: 12, background: 'var(--elevated)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 6 }}>
                    <span className="small" style={{ fontWeight: 600 }}>{cap.module}</span>
                    <span className="tiny tag">{cap.state}</span>
                  </div>
                  <div className="tiny muted" style={{ marginTop: 4 }}>{cap.summary}</div>
                </div>
              ))}
            </div>
          ) : (
            <p className="muted small">Not currently registered in FinQuant's deep Indian research corpus.</p>
          )}
        </section>
      ) : null}

      {tab === 'technicals' ? (
        <section className="card">
          <h2 className="section-title" style={{ marginBottom: 12 }}>Price &amp; Technical Summary ({range})</h2>
          <div className="metrics-grid">
            <div className="metric"><span>Observations</span><strong>{pts.length}</strong></div>
            <div className="metric"><span>SMA 20</span><strong>{fmtNum(sma20, 2, '₹')}</strong></div>
            <div className="metric"><span>SMA 50</span><strong>{fmtNum(sma50, 2, '₹')}</strong></div>
            <div className="metric"><span>Period High</span><strong>{pts.length ? fmtNum(Math.max(...pts.map((p) => p.close)), 2, '₹') : '—'}</strong></div>
          </div>
          <p className="small muted">Computed deterministically from the daily close observations returned for the active range.</p>
        </section>
      ) : null}

      {tab === 'financials' ? (
        <section className="card">
          <div className="panel-head">
            <h2>Financial Statements &amp; Ratios</h2>
            {finCov ? <span className="tag">Human-verified: {finCov.human_verified_facts}/{finCov.facts_extracted}</span> : null}
          </div>
          {finCov && finCov.source_notes.map((n, i) => (
            <div key={i} className="small" style={{ color: 'var(--warning)', marginBottom: 6 }}>• {n}</div>
          ))}
          {finStmt && finStmt.rows.length > 0 ? (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Line Item</th>
                    <th>Unit / Std</th>
                    {finStmt.periods.map((p) => <th key={p} className="r">{p}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {finStmt.rows.map((r) => (
                    <tr key={r.normalized_metric}>
                      <td style={{ fontWeight: 500 }}>{r.display_name}</td>
                      <td className="tiny muted">{r.currency} {r.unit} · {r.accounting_standard}</td>
                      {finStmt.periods.map((p) => <td key={p} className="r num">{r.period_raw_values[p] ?? '—'}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="muted small">No structured financial statement facts available for {sym}.</p>
          )}
          {finMetrics && finMetrics.metrics.length > 0 ? (
            <div className="metrics-grid" style={{ marginTop: 16 }}>
              {finMetrics.metrics.map((m) => (
                <div key={m.metric_id} className="metric">
                  <span>{m.display_name}</span>
                  <strong>{m.value ?? '—'} {m.unit === 'percent' ? '%' : m.unit === 'ratio' ? 'x' : m.unit}</strong>
                  <span className="tiny">{m.formula_expression}</span>
                </div>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}

      {tab === 'filings' ? (
        <section className="card">
          <div className="panel-head">
            <h2>Filings &amp; Evidence Explorer</h2>
            <button type="button" className="btn btn-ghost" onClick={() => navigate(`/research?ticker=${encodeURIComponent(sym)}`)}>
              Open full Research Workspace →
            </button>
          </div>
          <form onSubmit={onSearchEvidence} style={{ display: 'flex', gap: 8, marginBottom: 14, flexWrap: 'wrap' }}>
            <input
              type="search"
              value={evQuery}
              onChange={(e) => setEvQuery(e.target.value)}
              placeholder={`Search ${sym} filings (e.g. revenue, capex, risk factors)…`}
              style={{ flex: '1 1 260px' }}
            />
            <button type="submit" className="btn btn-primary" disabled={evLoading}>
              {evLoading ? 'Searching…' : 'Search Evidence'}
            </button>
          </form>
          {evResults.length > 0 ? (
            <div className="rag-citation-list" style={{ marginBottom: 16 }}>
              {evResults.map((ev) => {
                const href = safeUrl(ev.source_url)
                return (
                  <article key={ev.chunk_id} className="rag-citation-card">
                    <div className="small" style={{ fontWeight: 600 }}>{ev.document_title}</div>
                    <div className="tiny muted">{ev.financial_year} · {ev.consolidated_or_standalone} · {ev.section} · {ev.page_start ? `p.${ev.page_start}` : 'Page unavailable'}</div>
                    <p className="small" style={{ margin: '6px 0' }}>{ev.excerpt}</p>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                      <code className="tiny muted">{ev.chunk_id}</code>
                      {href ? <a href={href} target="_blank" rel="noreferrer" className="tiny" style={{ color: 'var(--accent)' }}>Official source ↗</a> : null}
                    </div>
                  </article>
                )
              })}
            </div>
          ) : null}
          {docs.length === 0 ? (
            <p className="muted small">No official filings registered or indexed for {sym}.</p>
          ) : (
            <div className="table-scroll">
              <table>
                <thead><tr><th>Document</th><th>Type</th><th>Period</th><th>Basis</th><th>Status</th><th>Source</th></tr></thead>
                <tbody>
                  {docs.map((d) => {
                    const href = safeUrl(d.source_url)
                    return (
                      <tr key={d.document_id}>
                        <td className="small" style={{ fontWeight: 500 }}>{d.document_title}</td>
                        <td className="tiny muted">{d.document_type}</td>
                        <td className="tiny mono">{d.financial_year}</td>
                        <td className="tiny muted">{d.standalone_or_consolidated}</td>
                        <td><span className="tag">{d.extraction_status}</span></td>
                        <td>{href ? <a href={href} target="_blank" rel="noreferrer" className="tiny" style={{ color: 'var(--accent)' }}>Link ↗</a> : '—'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : null}

      {tab === 'quant' ? (
        <section className="card">
          <h2 className="section-title" style={{ marginBottom: 8 }}>Quantitative Forecast Validation</h2>
          <p className="small muted">
            Walk-forward validation and honest baseline comparisons are owned deterministically by Python. Open Quant Lab to run custom horizons or inspect diagnostics.
          </p>
          <button type="button" className="btn btn-primary" onClick={() => navigate(`/quant?ticker=${encodeURIComponent(sym)}`)}>
            Open in Quant Lab →
          </button>
        </section>
      ) : null}

      {tab === 'risk' ? (
        <section className="card">
          <h2 className="section-title" style={{ marginBottom: 8 }}>Statistical Risk &amp; Drawdown Analysis</h2>
          <p className="small muted">
            Historical volatility, drawdowns, VaR, Expected Shortfall, and Kupiec/Christoffersen backtesting live in Quant Lab and Portfolio.
          </p>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-primary" onClick={() => navigate(`/quant?ticker=${encodeURIComponent(sym)}`)}>
              Open Risk Lab →
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => navigate('/portfolio')}>
              Add to Portfolio Analysis
            </button>
          </div>
        </section>
      ) : null}

      {tab === 'news' ? (
        <section className="card">
          <h2 className="section-title" style={{ marginBottom: 12 }}>Corporate Actions &amp; Events</h2>
          {(overview?.corporate_events ?? []).length > 0 ? (
            <div style={{ display: 'grid', gap: 10 }}>
              {overview!.corporate_events.map((ev, i) => (
                <article key={i} style={{ border: '1px solid var(--border)', borderRadius: 6, padding: 12, background: 'var(--elevated)' }}>
                  <div className="small" style={{ fontWeight: 600 }}>{String(ev.event_type || 'event').toUpperCase()} · {String(ev.effective_date || '')}</div>
                  <p className="small" style={{ margin: '4px 0' }}>{String(ev.summary || '')}</p>
                  <div className="tiny muted">{String(ev.impact_note || '')}</div>
                </article>
              ))}
            </div>
          ) : (
            <p className="muted small">No live news feed configured. FinQuant never shows placeholder news articles.</p>
          )}
        </section>
      ) : null}
    </div>
  )
}
