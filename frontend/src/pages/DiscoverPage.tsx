import { ArrowRight, FileText, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { getPlatformDashboardSummary, searchMarkets } from '../services/api'
import type { DashboardSummaryResponse, MarketSearchResult } from '../types'

export function DiscoverPage({ navigate }: { navigate: (to: string) => void }) {
  const [summary, setSummary] = useState<DashboardSummaryResponse | null>(null)
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState<MarketSearchResult[]>([])
  const [searching, setSearching] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    getPlatformDashboardSummary()
      .then(setSummary)
      .catch((e) => setError(e instanceof Error ? e.message : 'Unable to load issuer registry.'))
  }, [])

  const onSearch = (e: React.FormEvent) => {
    e.preventDefault()
    if (!query.trim()) return
    setSearching(true)
    searchMarkets(query.trim())
      .then((res) => setHits(res.results))
      .catch(() => setHits([]))
      .finally(() => setSearching(false))
  }

  return (
    <div>
      <div className="markets-hero">
        <div>
          <p className="eyebrow">DISCOVER ISSUERS</p>
          <h1>Indian Research Coverage</h1>
          <p>
            Browse canonical legal issuers with filing lineage, accounting standards, and verified coverage indicators.
            Pre-demerger historical Tata Motors stays strictly separate from successor entities.
          </p>
        </div>
      </div>

      <form className="card" onSubmit={onSearch} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <Search size={16} className="muted" aria-hidden="true" />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search NSE/BSE symbol or company name (e.g. TCS, Infosys, HDFC)…"
          aria-label="Discover search"
          style={{ flex: '1 1 260px' }}
        />
        <button type="submit" className="btn btn-primary" disabled={searching}>
          {searching ? 'Searching…' : 'Search'}
        </button>
      </form>

      {hits.length > 0 ? (
        <section className="card">
          <h2 className="section-title" style={{ marginBottom: 12 }}>Search Results</h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 12 }}>
            {hits.map((h) => (
              <button
                key={`${h.symbol}-${h.exchange}`}
                type="button"
                className="card"
                style={{ marginBottom: 0, textAlign: 'left', cursor: 'pointer' }}
                onClick={() => navigate(`/equity/${encodeURIComponent(h.symbol)}`)}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <strong className="mono">{h.symbol}</strong>
                  {h.in_research_corpus ? <span className="pill-subtle">In Corpus</span> : <span className="tiny muted">{h.exchange}</span>}
                </div>
                <div className="small muted" style={{ marginTop: 4 }}>{h.name}</div>
              </button>
            ))}
          </div>
        </section>
      ) : null}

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
