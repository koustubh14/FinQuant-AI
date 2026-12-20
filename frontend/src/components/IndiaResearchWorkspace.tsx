import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  getIndiaCompanies,
  getIndiaCorpusStatus,
  getIndiaDocuments,
  searchIndiaFilings,
} from '../services/api'
import type {
  IndiaCompany,
  IndiaCorpusStatus,
  IndiaDocument,
  IndiaSearchResponse,
  RetrievalStrategy,
} from '../types'
import { safeUrl } from '../utils'

const SAMPLE_QUERIES = [
  "How did Reliance's consolidated revenue change across the last two annual reports?",
  'What are HDFC Bank risk management priorities and capital adequacy disclosures?',
  'What does Tata Motors disclose about its demerger and JLR performance?',
]

const STATUS_BADGE: Record<string, string> = {
  extracted: 'Indexed',
  partial_ocr_required: 'Indexed (partial OCR)',
  inaccessible: 'HTTP 403 / Manual URL',
  pending_manual_url: 'Pending manual URL',
  failed_download: 'Download failed',
  failed_extraction: 'Extraction failed',
  pending: 'Pending',
}

export function IndiaResearchWorkspace() {
  const [companies, setCompanies] = useState<IndiaCompany[]>([])
  const [documents, setDocuments] = useState<IndiaDocument[]>([])
  const [corpus, setCorpus] = useState<IndiaCorpusStatus | null>(null)
  const [ticker, setTicker] = useState('RELIANCE')
  const [fiscalYear, setFiscalYear] = useState('ALL')
  const [docType, setDocType] = useState('ALL')
  const [basis, setBasis] = useState<'all' | 'consolidated' | 'standalone'>('all')
  const [strategy, setStrategy] = useState<RetrievalStrategy>('rrf_reranked')
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [response, setResponse] = useState<IndiaSearchResponse | null>(null)

  useEffect(() => {
    let active = true
    Promise.all([getIndiaCompanies(), getIndiaCorpusStatus()])
      .then(([compRes, statusRes]) => {
        if (!active) return
        setCompanies(compRes.companies)
        setCorpus(statusRes)
      })
      .catch(() => {
        if (active) setError('India research API unavailable. Ensure backend is running.')
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    let active = true
    getIndiaDocuments(ticker)
      .then((res) => {
        if (active) setDocuments(res.documents)
      })
      .catch(() => {
        if (active) setDocuments([])
      })
    return () => {
      active = false
    }
  }, [ticker])

  const selectedCompany = companies.find((c) => c.nse_symbol === ticker)
  const availableYears = Array.from(new Set(documents.map((d) => d.financial_year))).sort().reverse()

  async function runSearch(q: string) {
    const trimmed = q.trim()
    if (trimmed.length < 3) return
    setLoading(true)
    setError('')
    try {
      const res = await searchIndiaFilings({
        query: trimmed,
        ticker,
        financial_years: fiscalYear === 'ALL' ? [] : [fiscalYear],
        document_types: docType === 'ALL' ? [] : [docType],
        reporting_basis: basis,
        strategy,
        top_k: 6,
      })
      setResponse(res)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to search Indian filings.')
    } finally {
      setLoading(false)
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void runSearch(query)
  }

  return (
    <section className="panel rag-panel" id="india-research">
      <div className="panel-head">
        <div>
          <p className="eyebrow">Phase 1 / India-First Financial Evidence Intelligence</p>
          <h2>Indian Filing Research Workspace</h2>
        </div>
        <span className="tag">
          {corpus
            ? `${corpus.chunks_indexed} chunks · ${corpus.index_manifest?.indexed_document_count ?? 0}/${corpus.documents_in_manifest} docs · ₹0 Local`
            : '₹0 Evidence-First'}
        </span>
      </div>

      <p className="small muted">
        Canonical NSE/BSE issuer registry with official-source provenance, page-level lineage,
        SHA-256 verification, and <strong>zero hosted LLM generation</strong>. Retrieval surfaces
        source disclosures only — deterministic cross-period calculations are planned for Phase 2.
      </p>

      {selectedCompany ? (
        <div className="callout small" style={{ marginBottom: 14 }}>
          <b>{selectedCompany.legal_issuer}</b> · {selectedCompany.exchange}:{' '}
          <span className="mono">{selectedCompany.nse_symbol}</span>
          {selectedCompany.bse_code ? ` / BSE ${selectedCompany.bse_code}` : ''}
          {selectedCompany.isin ? ` · ISIN ${selectedCompany.isin}` : ''} · {selectedCompany.sector}
          {selectedCompany.corporate_events.length > 0 ? (
            <div style={{ marginTop: 4 }}>
              <b>Corporate action alert:</b> {selectedCompany.corporate_events[0].summary}{' '}
              ({selectedCompany.corporate_events[0].effective_date}).{' '}
              {selectedCompany.corporate_events[0].impact_note}
            </div>
          ) : null}
        </div>
      ) : null}

      <form className="rag-form" onSubmit={onSubmit}>
        <label className="rag-ticker">
          Company
          <select value={ticker} onChange={(e) => { setTicker(e.target.value); setFiscalYear('ALL') }}>
            {(companies.length ? companies.map((c) => c.nse_symbol) : ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'TATAMOTORS_LEGACY', 'TMPV', 'TMCV']).map((sym) => (
              <option key={sym} value={sym}>
                {sym}
              </option>
            ))}
          </select>
        </label>
        <label className="rag-ticker">
          Fiscal Year
          <select value={fiscalYear} onChange={(e) => setFiscalYear(e.target.value)}>
            <option value="ALL">All years</option>
            {availableYears.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
        </label>
        <label className="rag-ticker">
          Doc Type
          <select value={docType} onChange={(e) => setDocType(e.target.value)}>
            <option value="ALL">All types</option>
            <option value="annual_report">Annual report</option>
            <option value="quarterly_results">Quarterly results</option>
          </select>
        </label>
        <label className="rag-ticker">
          Basis
          <select value={basis} onChange={(e) => setBasis(e.target.value as 'all' | 'consolidated' | 'standalone')}>
            <option value="all">All</option>
            <option value="consolidated">Consolidated</option>
            <option value="standalone">Standalone</option>
          </select>
        </label>
        <label className="rag-ticker">
          Strategy
          <select value={strategy} onChange={(e) => setStrategy(e.target.value as RetrievalStrategy)}>
            <option value="rrf_reranked">RRF + Rerank</option>
            <option value="rrf_mmr">RRF + MMR</option>
            <option value="rrf">Hybrid RRF</option>
            <option value="dense">Dense FAISS</option>
            <option value="bm25">BM25</option>
            <option value="tfidf">TF-IDF</option>
          </select>
        </label>
        <label className="rag-question">
          Filing Query
          <input
            required
            minLength={3}
            maxLength={1000}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="e.g. consolidated revenue across last two annual reports"
          />
        </label>
        <button className="primary-button" type="submit" disabled={loading || query.trim().length < 3}>
          {loading ? 'Searching…' : 'Search Filings'}
        </button>
      </form>

      <div className="rag-examples">
        {SAMPLE_QUERIES.map((sample) => (
          <button
            key={sample}
            type="button"
            className="rag-chip"
            disabled={loading}
            onClick={() => {
              setQuery(sample)
              void runSearch(sample)
            }}
          >
            {sample}
          </button>
        ))}
      </div>

      {error ? (
        <div className="error" role="alert">
          <b>Search error.</b> {error}
        </div>
      ) : null}

      {response ? (
        <div className="rag-result" aria-live="polite">
          <div className="rag-meta-bar">
            <span className="rag-status rag-status-answered">{response.status.replace(/_/g, ' ')}</span>
            <span className="small muted">
              {response.strategy_requested} · dense: {response.dense_backend} · reranker:{' '}
              {response.reranker_mode} · {response.retrieval_ms.toFixed(1)} ms retrieval +{' '}
              {response.rerank_ms.toFixed(1)} ms rerank
            </span>
          </div>
          <p className="small muted">{response.evidence_note}</p>
          {response.warnings.length > 0 ? (
            <ul className="small muted rag-warnings">
              {response.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          ) : null}
          <div className="rag-citation-list">
            {response.results.map((item) => {
              const href = safeUrl(item.source_url)
              return (
                <article key={item.chunk_id} className="rag-citation-card">
                  <div className="rag-citation-head">
                    <strong>
                      {item.ticker} · {item.financial_year} · {item.section}
                    </strong>
                    <span className="mono small">
                      #{item.rank} · {item.score.toFixed(3)}
                    </span>
                  </div>
                  <p className="small muted">
                    {item.document_title} · {item.chunk_type} · {item.consolidated_or_standalone}
                    {item.page_start != null ? ` · p.${item.page_start}` : ''}
                    {item.units ? ` · ${item.units}` : ''}
                  </p>
                  <p className="small">{item.excerpt}</p>
                  {item.parent_context ? (
                    <details>
                      <summary>Expanded same-section context &amp; lineage</summary>
                      <p className="small muted">{item.parent_context}</p>
                      <p className="mono small wrap">
                        SHA-256: {item.lineage.document_checksum || 'unverified'}
                      </p>
                    </details>
                  ) : null}
                  <div className="rag-citation-foot">
                    <span className="mono small">{item.chunk_id}</span>
                    {href ? (
                      <a href={href} target="_blank" rel="noreferrer" className="text-button">
                        Official PDF ↗
                      </a>
                    ) : null}
                  </div>
                </article>
              )
            })}
          </div>
        </div>
      ) : null}

      <details style={{ marginTop: 14 }}>
        <summary>
          Document library for {ticker} ({documents.length} manifest entries)
        </summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Document ID</th>
                <th>Type</th>
                <th>FY</th>
                <th>Status</th>
                <th>Pages</th>
                <th>Source</th>
              </tr>
            </thead>
            <tbody>
              {documents.map((doc) => {
                const href = safeUrl(doc.source_url)
                return (
                  <tr key={doc.document_id}>
                    <td className="mono">{doc.document_id}</td>
                    <td>{doc.document_type}</td>
                    <td>{doc.financial_year}</td>
                    <td>{STATUS_BADGE[doc.extraction_status] || doc.extraction_status}</td>
                    <td>{doc.page_count ?? '—'}</td>
                    <td>
                      {href ? (
                        <a href={href} target="_blank" rel="noreferrer" className="text-button">
                          Link ↗
                        </a>
                      ) : (
                        '—'
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  )
}
