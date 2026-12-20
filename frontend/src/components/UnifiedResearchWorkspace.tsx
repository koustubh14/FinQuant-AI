import { useEffect, useState } from 'react'
import {
  generateUnifiedReport,
  getPlatformCompanyOverview,
  getPlatformDashboardSummary,
  getPlatformRuntimeCapabilities,
  getUnifiedReport,
  listUnifiedReports,
} from '../services/api'
import type {
  CapabilityState,
  CompanyOverviewResponse,
  DashboardSummaryResponse,
  PersistedReportSummary,
  RuntimeCapabilities,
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

function StatePill({ state }: { state: CapabilityState | string }) {
  return (
    <span
      style={{
        fontSize: '0.66rem',
        fontWeight: 700,
        padding: '0.14rem 0.42rem',
        borderRadius: 4,
        color: '#fff',
        background: STATE_COLOR[state] ?? '#5f6368',
        whiteSpace: 'nowrap',
      }}
    >
      {state}
    </span>
  )
}

export function UnifiedResearchWorkspace() {
  const [ticker, setTicker] = useState('RELIANCE')
  const [basis, setBasis] = useState<'consolidated' | 'standalone'>('consolidated')
  const [fy, setFy] = useState('FY2025-26')
  const [prevFy, setPrevFy] = useState('FY2024-25')
  const [customClaim, setCustomClaim] = useState('')
  const [riskRunId, setRiskRunId] = useState('')
  const [overview, setOverview] = useState<CompanyOverviewResponse | null>(null)
  const [dashboard, setDashboard] = useState<DashboardSummaryResponse | null>(null)
  const [runtimeCaps, setRuntimeCaps] = useState<RuntimeCapabilities | null>(null)
  const [history, setHistory] = useState<PersistedReportSummary[]>([])
  const [report, setReport] = useState<UnifiedResearchReport | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let active = true
    getPlatformDashboardSummary()
      .then((res) => {
        if (active) setDashboard(res)
      })
      .catch(() => {
        if (active) setNotice('Coverage summary matrix could not be loaded.')
      })
    getPlatformRuntimeCapabilities()
      .then((res) => {
        if (active) setRuntimeCaps(res)
      })
      .catch(() => {
        if (active) setNotice((prev) => prev || 'Runtime capability audit unavailable.')
      })
    return () => {
      active = false
    }
  }, [])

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
    listUnifiedReports(ticker)
      .then((res) => {
        if (active) setHistory(res.reports)
      })
      .catch(() => {
        if (active) setHistory([])
      })
    return () => {
      active = false
    }
  }, [ticker])

  async function onGenerateReport() {
    setLoading(true)
    setError('')
    try {
      const claimToUse =
        customClaim.trim() ||
        (ticker === 'HDFCBANK'
          ? 'HDFCBANK gross NPA was below 1.5% in FY2025-26'
          : `${ticker} revenue increased in ${fy}`)
      const res = await generateUnifiedReport({
        ticker,
        financial_year: fy,
        comparison_year: prevFy,
        basis,
        claims_to_verify: [claimToUse],
        ...(riskRunId.trim() ? { risk_analysis_ids: [riskRunId.trim()] } : {}),
      })
      setReport(res)
      listUnifiedReports(ticker)
        .then((h) => setHistory(h.reports))
        .catch(() => {})
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to assemble report.')
    } finally {
      setLoading(false)
    }
  }

  async function onLoadReport(researchId: string) {
    setLoading(true)
    setError('')
    try {
      const res = await getUnifiedReport(researchId)
      setReport(res)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to retrieve persisted report.')
    } finally {
      setLoading(false)
    }
  }

  function downloadFile(content: string, filename: string, mime: string) {
    const blob = new Blob([content], { type: mime })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <section id="unified-platform" className="panel" aria-labelledby="p5-heading">
      <div className="panel-head">
        <div>
          <p className="eyebrow">PHASE 5.1 · UNIFIED EVIDENCE-FIRST PLATFORM · ₹0 RUNTIME COST</p>
          <h2 id="p5-heading">Unified Company Research &amp; Report Engine</h2>
          <p className="muted small">
            Single company research context uniting Evidence (Phase 1), Financial Facts &amp; Claims (Phase 2/2.1),
            Forecast Integrity (Phase 3/3.1), and Statistical Risk (Phase 4/4.1). Assembled deterministically —{' '}
            <strong>zero LLM calls</strong>.
          </p>
        </div>
      </div>

      {runtimeCaps ? (
        <div
          className="small"
          style={{
            border: '1px solid #d0d7de',
            borderRadius: 6,
            padding: '0.5rem 0.75rem',
            marginBottom: '0.85rem',
            background: '#f6f8fa',
          }}
        >
          <strong>Runtime:</strong> <code>{runtimeCaps.runtime_environment}</code> ·{' '}
          <strong>Persistence:</strong> <code>{String(runtimeCaps.persistence_enabled)}</code> ·{' '}
          <strong>Review Auth:</strong> <code>{runtimeCaps.review_auth_mode}</code>
          {runtimeCaps.review_auth_mode === 'disabled' ? (
            <span style={{ color: '#24292f' }}>
              {' '}— Human review submissions are disabled on this deployment. Review data is available in read-only mode.
            </span>
          ) : runtimeCaps.review_auth_mode === 'token_protected' ? (
            <span style={{ color: '#24292f' }}>
              {' '}— Human review submissions require an authorized API client. The browser interface is read-only.
            </span>
          ) : (
            <span style={{ color: '#9a6700' }}>
              {' '}— Human-review endpoints are restricted development functionality (local development only).
            </span>
          )}
        </div>
      ) : null}

      {notice ? <div className="small" style={{ color: '#9a6700', marginBottom: '0.5rem' }}>{notice}</div> : null}

      {dashboard ? (
        <details style={{ marginBottom: '0.9rem', border: '1px solid #d0d7de', borderRadius: 8, padding: '0.6rem 0.8rem' }}>
          <summary style={{ cursor: 'pointer', fontWeight: 600 }} className="small">
            7-Issuer Coverage Matrix (No composite quality score — pillars separated)
          </summary>
          <p className="small muted" style={{ margin: '0.35rem 0' }}>{dashboard.overall_quality_score_policy}</p>
          <div style={{ overflowX: 'auto' }}>
            <table className="small" style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr>
                  <th style={{ textAlign: 'left', padding: '0.3rem' }}>Issuer</th>
                  <th style={{ textAlign: 'left', padding: '0.3rem' }}>Filings</th>
                  <th style={{ textAlign: 'left', padding: '0.3rem' }}>Statements</th>
                  <th style={{ textAlign: 'left', padding: '0.3rem' }}>Banking</th>
                  <th style={{ textAlign: 'left', padding: '0.3rem' }}>Prices</th>
                  <th style={{ textAlign: 'left', padding: '0.3rem' }}>Forecast</th>
                  <th style={{ textAlign: 'left', padding: '0.3rem' }}>Risk</th>
                  <th style={{ textAlign: 'left', padding: '0.3rem' }}>Human Rev.</th>
                  <th style={{ textAlign: 'left', padding: '0.3rem' }}>Origin</th>
                </tr>
              </thead>
              <tbody>
                {dashboard.companies.map((c) => (
                  <tr key={c.company_id} style={{ borderTop: '1px solid #e0e3e7' }}>
                    <td style={{ padding: '0.3rem' }}>
                      <button
                        type="button"
                        className="ghost-button"
                        style={{ padding: '0.1rem 0.35rem', fontSize: '0.75rem' }}
                        onClick={() => setTicker(c.ticker)}
                      >
                        {c.ticker}
                      </button>
                    </td>
                    <td style={{ padding: '0.3rem' }}><StatePill state={c.indicators.official_filings} /></td>
                    <td style={{ padding: '0.3rem' }}><StatePill state={c.indicators.financial_statements} /></td>
                    <td style={{ padding: '0.3rem' }}><StatePill state={c.indicators.banking_metrics} /></td>
                    <td style={{ padding: '0.3rem' }}><StatePill state={c.indicators.historical_prices} /></td>
                    <td style={{ padding: '0.3rem' }}><StatePill state={c.indicators.forecast_validation} /></td>
                    <td style={{ padding: '0.3rem' }}><StatePill state={c.indicators.risk_analysis} /></td>
                    <td style={{ padding: '0.3rem' }}><StatePill state={c.indicators.human_reviewed_facts} /></td>
                    <td style={{ padding: '0.3rem' }}>{c.accounting_origins.join(', ') || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ) : null}

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.65rem', alignItems: 'end', marginBottom: '0.75rem' }}>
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
        <label style={{ flex: '1 1 220px' }}>
          Claim to verify (optional)
          <input
            type="text"
            value={customClaim}
            onChange={(e) => setCustomClaim(e.target.value)}
            placeholder={`${ticker} revenue increased by 10% in ${fy}`}
          />
        </label>
        <label style={{ flex: '0 1 180px' }}>
          Attach Risk Run ID (optional)
          <input
            type="text"
            value={riskRunId}
            onChange={(e) => setRiskRunId(e.target.value)}
            placeholder="RISK-..."
          />
        </label>
        <button type="button" className="primary-button" onClick={() => void onGenerateReport()} disabled={loading}>
          {loading ? 'Assembling…' : 'Generate 8-Section Report'}
        </button>
      </div>

      {report ? (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', marginBottom: '0.9rem' }}>
          <button
            type="button"
            className="ghost-button"
            onClick={() => downloadFile(report.markdown, `${report.research_id}.md`, 'text/markdown;charset=utf-8')}
          >
            Export Markdown
          </button>
          <button
            type="button"
            className="ghost-button"
            onClick={() => downloadFile(JSON.stringify(report, null, 2), `${report.research_id}.json`, 'application/json;charset=utf-8')}
          >
            Export JSON
          </button>
          <a
            className="ghost-button"
            href={`/api/platform/reports/${encodeURIComponent(report.research_id)}/csv`}
            download={`${report.research_id}.csv`}
            style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center' }}
          >
            Export CSV
          </a>
          <a
            className="ghost-button"
            href={`/api/platform/reports/${encodeURIComponent(report.research_id)}/html`}
            target="_blank"
            rel="noreferrer"
            style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center' }}
          >
            Print / PDF View
          </a>
        </div>
      ) : null}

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

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.6rem' }}>
            {overview.capabilities.map((cap) => (
              <article key={cap.module} style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.65rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.35rem' }}>
                  <span className="small" style={{ fontWeight: 600 }}>{cap.module}</span>
                  <StatePill state={cap.state} />
                </div>
                <div className="small muted" style={{ marginTop: '0.3rem' }}>
                  {cap.summary}
                </div>
              </article>
            ))}
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginTop: '0.75rem' }}>
            <a className="tag" href="#india-research">Evidence →</a>
            <a className="tag" href="#financial-intelligence">Financials &amp; Claims →</a>
            <a className="tag" href="#forecast-integrity">Forecast Integrity →</a>
            <a className="tag" href="#risk-intelligence">Risk Intelligence →</a>
          </div>
        </div>
      ) : null}

      {history.length > 0 ? (
        <div style={{ marginBottom: '0.9rem', border: '1px solid #d0d7de', borderRadius: 8, padding: '0.6rem 0.8rem' }}>
          <div className="small" style={{ fontWeight: 600, marginBottom: '0.35rem' }}>
            Persisted Immutable Reports for {ticker} ({history.length})
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
            {history.slice(0, 8).map((item) => (
              <button
                key={item.research_id}
                type="button"
                className="ghost-button"
                style={{ fontSize: '0.75rem', padding: '0.2rem 0.5rem' }}
                onClick={() => void onLoadReport(item.research_id)}
              >
                {item.research_id} ({item.overall_completeness})
              </button>
            ))}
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
              Content: <code>{(report.content_sha256 || '').slice(0, 12)}</code> ·
              Envelope: <code>{report.report_sha256.slice(0, 12)}</code> ·{' '}
              <code>{report.reproducibility_status ?? 'PARTIALLY_REPRODUCIBLE'}</code> · llm_used: false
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
                  {sec.numeric_claims && sec.numeric_claims.length > 0 ? (
                    <span className="muted"> · {sec.numeric_claims.length} tagged claims</span>
                  ) : null}
                </summary>
                {sec.warnings.map((w, i) => (
                  <div key={i} className="small" style={{ color: '#b06000', marginTop: '0.25rem' }}>
                    Warning: {w}
                  </div>
                ))}
                {sec.numeric_claims && sec.numeric_claims.length > 0 ? (
                  <div style={{ overflowX: 'auto', marginTop: '0.35rem' }}>
                    <table className="small" style={{ width: '100%', borderCollapse: 'collapse' }}>
                      <thead>
                        <tr>
                          <th style={{ textAlign: 'left', padding: '0.2rem' }}>Tag</th>
                          <th style={{ textAlign: 'left', padding: '0.2rem' }}>Label</th>
                          <th style={{ textAlign: 'left', padding: '0.2rem' }}>Value</th>
                          <th style={{ textAlign: 'left', padding: '0.2rem' }}>Unit</th>
                          <th style={{ textAlign: 'left', padding: '0.2rem' }}>Source / Formula</th>
                        </tr>
                      </thead>
                      <tbody>
                        {sec.numeric_claims.map((nc) => (
                          <tr key={nc.claim_id} style={{ borderTop: '1px solid #eee' }}>
                            <td style={{ padding: '0.2rem' }}><code>{nc.tag}</code></td>
                            <td style={{ padding: '0.2rem' }}>{nc.label}</td>
                            <td style={{ padding: '0.2rem' }}><code>{nc.value}</code></td>
                            <td style={{ padding: '0.2rem' }}>{nc.unit}{nc.currency ? ` ${nc.currency}` : ''}</td>
                            <td style={{ padding: '0.2rem' }}>{nc.formula_id || nc.source_document_id || '—'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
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
