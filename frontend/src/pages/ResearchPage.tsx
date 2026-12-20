import { BookOpen, ExternalLink, Search, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { FinancialIntelligenceWorkspace } from '../components/FinancialIntelligenceWorkspace'
import { UnifiedResearchWorkspace } from '../components/UnifiedResearchWorkspace'
import { askIndiaResearch, getIndiaCompanies, getIndiaCorpusStatus } from '../services/api'
import type { IndiaCompany, IndiaCorpusStatus, IndiaResearchAskResponse } from '../types'
import { safeUrl } from '../utils'

const SAMPLE_QUESTIONS = [
  'What drove the change in operating margin?',
  'What are the principal business risks disclosed in the annual report?',
  'What does management disclose about capital expenditure?',
  'Compare consolidated and standalone revenue disclosures.',
  'Find evidence about debt and borrowings movement.',
]

export function ResearchPage({ defaultTicker }: { defaultTicker?: string }) {
  const [companies, setCompanies] = useState<IndiaCompany[]>([])
  const [corpus, setCorpus] = useState<IndiaCorpusStatus | null>(null)
  const [ticker, setTicker] = useState(defaultTicker || 'RELIANCE')
  const [fy, setFy] = useState('')
  const [docType, setDocType] = useState('')
  const [basis, setBasis] = useState<'consolidated' | 'standalone' | 'all'>('all')
  const [question, setQuestion] = useState(SAMPLE_QUESTIONS[1])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [res, setRes] = useState<IndiaResearchAskResponse | null>(null)

  useEffect(() => {
    getIndiaCompanies().then((r) => setCompanies(r.companies)).catch(() => {})
    getIndiaCorpusStatus().then(setCorpus).catch(() => {})
  }, [])

  useEffect(() => {
    if (defaultTicker) setTicker(defaultTicker)
  }, [defaultTicker])

  const runSearch = async (e?: React.FormEvent, overrideQ?: string) => {
    if (e) e.preventDefault()
    const q = (overrideQ ?? question).trim()
    if (q.length < 3) return
    setLoading(true)
    setError('')
    try {
      const out = await askIndiaResearch({
        query: q,
        ticker: ticker || undefined,
        financial_years: fy ? [fy] : undefined,
        document_types: docType ? [docType] : undefined,
        reporting_basis: basis,
        top_k: 6,
      })
      setRes(out)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Evidence retrieval failed.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div>
      <div className="markets-hero">
        <div>
          <p className="eyebrow">FILINGS TO INSIGHT · INDIA RESEARCH CORPUS</p>
          <h1>Evidence-First Research</h1>
          <p>
            Retrieve page-level disclosures from official Indian corporate filings and verify financial claims deterministically.
            Never mixes legacy US/AAPL filings into Indian issuer research.
          </p>
        </div>
        {corpus ? (
          <div className="tag" style={{ padding: '8px 12px' }}>
            <BookOpen size={13} /> {corpus.companies_registered} issuers · {corpus.documents_in_manifest} manifest docs · {corpus.chunks_indexed.toLocaleString('en-IN')} chunks
          </div>
        ) : null}
      </div>

      <section className="card">
        <form onSubmit={(e) => void runSearch(e)} style={{ display: 'grid', gap: 12 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
            <label className="small muted" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              Company
              <select value={ticker} onChange={(e) => setTicker(e.target.value)} aria-label="Research company">
                <option value="">All Indian issuers</option>
                {companies.map((c) => (
                  <option key={c.company_id} value={c.nse_symbol}>
                    {c.nse_symbol} — {c.legal_issuer}
                  </option>
                ))}
              </select>
            </label>
            <label className="small muted" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              Financial Year
              <select value={fy} onChange={(e) => setFy(e.target.value)} aria-label="Research financial year">
                <option value="">All periods</option>
                <option value="FY2025-26">FY2025-26</option>
                <option value="FY2024-25">FY2024-25</option>
                <option value="FY2026-27">FY2026-27</option>
              </select>
            </label>
            <label className="small muted" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              Document Type
              <select value={docType} onChange={(e) => setDocType(e.target.value)} aria-label="Research document type">
                <option value="">All types</option>
                <option value="annual_report">Annual Report</option>
                <option value="quarterly_results">Quarterly Results</option>
              </select>
            </label>
            <label className="small muted" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              Basis
              <select value={basis} onChange={(e) => setBasis(e.target.value as 'consolidated' | 'standalone' | 'all')} aria-label="Reporting basis">
                <option value="all">All bases</option>
                <option value="consolidated">Consolidated</option>
                <option value="standalone">Standalone</option>
              </select>
            </label>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask a filing-grounded research question…"
              aria-label="Research question"
              style={{ flex: '1 1 300px' }}
            />
            <button type="submit" className="btn btn-primary" disabled={loading}>
              <Search size={14} /> {loading ? 'Searching…' : 'Retrieve Evidence'}
            </button>
          </div>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {SAMPLE_QUESTIONS.map((sq) => (
              <button
                key={sq}
                type="button"
                className="rag-chip"
                onClick={() => {
                  setQuestion(sq)
                  void runSearch(undefined, sq)
                }}
              >
                {sq}
              </button>
            ))}
          </div>
        </form>

        {error ? <div className="error-box" role="alert" style={{ marginTop: 12 }}>{error}</div> : null}

        {res ? (
          <div style={{ marginTop: 18, borderTop: '1px solid var(--border)', paddingTop: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Sparkles size={15} color="var(--accent)" aria-hidden="true" />
                <strong className="small">AI Synthesis Status:</strong>
                <span className="tag">{res.generation_status}</span>
                <span className="tiny muted">({res.generation_provider})</span>
              </div>
              <span className="tiny muted">{res.evidence.length} passage(s) · {res.retrieval_ms.toFixed(0)} ms</span>
            </div>

            {res.answer ? (
              <div style={{ padding: 14, borderRadius: 8, background: 'var(--accent-soft)', border: '1px solid var(--border)', marginBottom: 14 }}>
                <p className="small" style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{res.answer}</p>
                {res.cited_chunk_ids.length > 0 ? (
                  <div className="tiny muted" style={{ marginTop: 8 }}>
                    Validated citations: {res.cited_chunk_ids.map((id) => <code key={id} style={{ marginRight: 6 }}>{id}</code>)}
                  </div>
                ) : null}
              </div>
            ) : (
              <div style={{ padding: 12, borderRadius: 8, background: 'var(--warning-bg)', border: '1px solid var(--warning-border)', color: 'var(--warning)', marginBottom: 14 }} className="small">
                <strong>Evidence-only mode:</strong> LLM answer synthesis is unavailable (configure <code>GEMINI_API_KEY</code> on the server to enable grounded synthesis). All retrieved filing passages below are genuine source excerpts.
              </div>
            )}

            {res.warnings.map((w, i) => (
              <div key={i} className="tiny" style={{ color: 'var(--warning)', marginBottom: 6 }}>• {w}</div>
            ))}

            {res.evidence.length === 0 ? (
              <p className="muted small">No matching passages found in the India research corpus for these filters.</p>
            ) : (
              <div className="rag-citation-list">
                {res.evidence.map((ev) => {
                  const href = safeUrl(ev.source_url)
                  return (
                    <article key={ev.chunk_id} className="rag-citation-card">
                      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 6, marginBottom: 4 }}>
                        <span className="small" style={{ fontWeight: 600 }}>{ev.legal_issuer}</span>
                        <span className="tiny mono muted">{ev.score.toFixed(2)}</span>
                      </div>
                      <div className="tiny muted" style={{ marginBottom: 6 }}>
                        {ev.document_title} · {ev.financial_year} · {ev.consolidated_or_standalone} · {ev.section} ·{' '}
                        {ev.page_start ? `p.${ev.page_start}` : 'Page unavailable'}
                      </div>
                      <p className="small" style={{ margin: '0 0 8px' }}>{ev.excerpt}</p>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                        <code className="tiny muted">{ev.chunk_id}</code>
                        {href ? (
                          <a href={href} target="_blank" rel="noreferrer" className="tiny" style={{ color: 'var(--accent)', display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                            Source <ExternalLink size={11} />
                          </a>
                        ) : null}
                      </div>
                    </article>
                  )
                })}
              </div>
            )}
          </div>
        ) : null}
      </section>

      <UnifiedResearchWorkspace />
      <FinancialIntelligenceWorkspace />
    </div>
  )
}
