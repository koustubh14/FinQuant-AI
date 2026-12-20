import { useEffect, useState } from 'react'
import {
  generateUnifiedReport,
  getPlatformCompanyOverview,
} from '../services/api'
import type {
  CompanyOverviewResponse,
  UnifiedResearchReport,
} from '../types'

const ISSUERS = [
  'RELIANCE',
  'HDFCBANK',
  'INFY',
  'TCS',
  'TMPV',
  'TMCV',
  'TATAMOTORS_LEGACY',
]

const STATE_COLOR: Record<string, string> = {
  AVAILABLE: '#137333',
  PARTIALLY_AVAILABLE: '#b06000',
  MISSING_DATA: '#5f6368',
  INACCESSIBLE: '#c5221f',
  STALE: '#e37400',
  NOT_APPLICABLE: '#7b1fa2',
}

export function UnifiedResearchWorkspace() {
  const [ticker, setTicker] = useState('RELIANCE')
  const [basis, setBasis] = useState<'consolidated' | 'standalone'>('consolidated')
  const [fy, setFy] = useState('FY2025-26')
  const [prevFy, setPrevFy] = useState('FY2024-25')
  const [overview, setOverview] = useState<CompanyOverviewResponse | null>(null)
  const [report, setReport] = useState<UnifiedResearchReport | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    setError('')
    setReport(null)
    getPlatformCompanyOverview(ticker)
      .then((res) => {
        if (active) setOverview(res)
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : 'Unable to load company overview.')
      })
    return () => {
      active = false
    }
  }, [ticker])

  async function onGenerateReport() {
    setLoading(true)
    setError('')
    try {
      const sampleClaim =
        ticker === 'HDFCBANK'
          ? 'HDFCBANK gross NPA was below 1.5% in FY2025-26'
          : `${ticker} revenue increased in ${fy}`
      const res = await generateUnifiedReport({
        ticker,
        financial_year: fy,
        comparison_year: prevFy,
        basis,
        claims_to_verify: [sampleClaim],
      })
      setReport(res)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to assemble report.')
    } finally {
      setLoading(false)
    }
  }

  function downloadMarkdown() {
    if (!report) return
    const blob = new Blob([report.markdown], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${report.research_id}.md`
    a.click()
    URL.revokeObjectURL(url)
  }

  function downloadJson() {
    if (!report) return
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${report.research_id}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <section id="unified-platform" className="panel" aria-labelledby="p5-heading">
      <div className="panel-head">
        <div>
          <p className="eyebrow">PHASE 5 · UNIFIED EVIDENCE-FIRST PLATFORM · ₹0 RUNTIME COST</p>
          <h2 id="p5-heading">Unified Company Research &amp; Report Engine</h2>
          <p className="muted small">
            Single company research context uniting Evidence (Phase 1), Financial Facts &amp; Claims (Phase 2/2.1),
            Forecast Integrity (Phase 3/3.1), and Statistical Risk (Phase 4/4.1). Assembled deterministically —{' '}
            <strong>zero LLM calls</strong>.
          </p>
        </div>
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.65rem', alignItems: 'end', marginBottom: '1rem' }}>
        <label>
          Company
          <select value={ticker} onChange={(e) => setTicker(e.target.value)}>
            {ISSUERS.map((sym) => (
              <option key={sym} value={sym}>
                {sym}
              </option>
            ))}
          </select>
        </label>
        <label>
          Basis
          <select value={basis} onChange={(e) => setBasis(e.target.value as 'consolidated' | 'standalone')}>
            <option value="consolidated">Consolidated</option>
            <option value="standalone">Standalone</option>
          </select>
        </label>
        <label>
          Period
          <select value={fy} onChange={(e) => setFy(e.target.value)}>
            <option value="FY2025-26">FY2025-26</option>
            <option value="FY2024-25">FY2024-25</option>
          </select>
        </label>
        <label>
          Prior
          <select value={prevFy} onChange={(e) => setPrevFy(e.target.value)}>
            <option value="FY2024-25">FY2024-25</option>
            <option value="FY2023-24">FY2023-24</option>
          </select>
        </label>
        <button type="button" className="primary-button" onClick={() => void onGenerateReport()} disabled={loading}>
          {loading ? 'Assembling…' : 'Generate 8-Section Report'}
        </button>
        {report ? (
          <>
            <button type="button" className="ghost-button" onClick={downloadMarkdown}>
              Export Markdown
            </button>
            <button type="button" className="ghost-button" onClick={downloadJson}>
              Export JSON
            </button>
          </>
        ) : null}
      </div>

      {error ? (
        <div className="error" role="alert">
          {error}
        </div>
      ) : null}

      {overview ? (
        <div style={{ marginBottom: '1rem' }}>
          <div style={{ border: '1px solid #d0d7de', borderRadius: 8, padding: '0.85rem', marginBottom: '0.75rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
              <div>
                <h3 style={{ margin: 0 }}>
                  {overview.context.legal_issuer} ({overview.context.ticker})
                </h3>
                <div className="small muted">
                  {overview.sector} · {overview.industry} · Exchange: {overview.context.exchange}
                  {overview.bse_code ? ` (BSE: ${overview.bse_code})` : ''} · ISIN: {overview.context.isin ?? 'N/A'}
                </div>
              </div>
              <div className="small muted" style={{ textAlign: 'right' }}>
                Filings: <strong>{overview.available_filings_count}/{overview.total_manifest_filings}</strong> ·
                Latest period: <strong>{overview.latest_reporting_period ?? 'N/A'}</strong>
                <div>As-of: {overview.context.research_as_of_date}</div>
              </div>
            </div>
            {overview.missing_data_notices.length > 0 ? (
              <div className="small" style={{ color: '#b06000', marginTop: '0.45rem' }}>
                {overview.missing_data_notices.map((n, i) => (
                  <div key={i}>• {n}</div>
                ))}
              </div>
            ) : null}
          </div>

          {/* Capability completeness matrix */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.6rem' }}>
            {overview.capabilities.map((cap) => (
              <article key={cap.module} style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.65rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.35rem' }}>
                  <span className="small" style={{ fontWeight: 600 }}>{cap.module}</span>
                  <span
                    style={{
                      fontSize: '0.68rem',
                      fontWeight: 700,
                      padding: '0.15rem 0.45rem',
                      borderRadius: 4,
                      color: '#fff',
                      background: STATE_COLOR[cap.state] ?? '#5f6368',
                    }}
                  >
                    {cap.state}
                  </span>
                </div>
                <div className="small muted" style={{ marginTop: '0.3rem' }}>
                  {cap.summary}
                </div>
              </article>
            ))}
          </div>

          {/* Quick section navigation pills */}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginTop: '0.75rem' }}>
            <a className="tag" href="#india-research">Evidence →</a>
            <a className="tag" href="#financial-intelligence">Financials &amp; Claims →</a>
            <a className="tag" href="#forecast-integrity">Forecast Integrity →</a>
            <a className="tag" href="#risk-intelligence">Risk Intelligence →</a>
          </div>
        </div>
      ) : null}

      {report ? (
        <div style={{ border: '1px solid #137333', borderRadius: 8, padding: '0.9rem', background: '#f8fff9' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
            <strong>
              Research Report <code>{report.research_id}</code> ({report.overall_completeness})
            </strong>
            <span className="small muted">
              SHA-256: <code>{report.report_sha256.slice(0, 12)}</code> · llm_used: false
            </span>
          </div>
          <p className="small" style={{ marginTop: '0.4rem' }}>
            {report.executive_summary}
          </p>
          <div style={{ display: 'grid', gap: '0.4rem' }}>
            {report.sections.map((sec) => (
              <details key={sec.key} style={{ background: '#fff', border: '1px solid #e0e3e7', borderRadius: 6, padding: '0.45rem 0.65rem' }}>
                <summary style={{ cursor: 'pointer', fontWeight: 600 }} className="small">
                  Section {sec.number}: {sec.title}{' '}
                  <span style={{ color: STATE_COLOR[sec.status] ?? '#5f6368' }}>({sec.status})</span>
                </summary>
                {sec.warnings.map((w, i) => (
                  <div key={i} className="small" style={{ color: '#b06000', marginTop: '0.25rem' }}>
                    Warning: {w}
                  </div>
                ))}
                <pre className="small" style={{ whiteSpace: 'pre-wrap', marginTop: '0.35rem', maxHeight: 260, overflow: 'auto' }}>
                  {JSON.stringify(sec.data, null, 2)}
                </pre>
              </details>
            ))}
          </div>
          <p className="small muted" style={{ marginTop: '0.5rem' }}>
            {report.disclaimer}
          </p>
        </div>
      ) : null}
    </section>
  )
}
