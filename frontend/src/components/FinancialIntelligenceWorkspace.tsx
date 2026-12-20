import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  getFinancialCoverage,
  getFinancialFacts,
  getFinancialMetrics,
  getFinancialStatement,
  verifyFinancialClaim,
} from '../services/api'
import type {
  ClaimVerifyResponse,
  FinancialCoverageResponse,
  FinancialFact,
  FinancialMetricsResponse,
  FinancialStatementResponse,
  FinancialStatementType,
} from '../types'
import { safeUrl } from '../utils'

const ISSUERS = [
  'RELIANCE',
  'HDFCBANK',
  'INFY',
  'TMPV',
  'TATAMOTORS_LEGACY',
  'TMCV',
  'TCS',
]

const SAMPLE_CLAIMS = [
  'RELIANCE revenue increased by 30% in FY2025-26',
  'RELIANCE operating cash flow was negative in FY2025-26',
  'HDFCBANK net interest income increased by 6.78% in FY2025-26',
  'HDFCBANK gross NPA was below 1.5% in FY2025-26',
  'INFY operating margin improved in FY2025-26',
  'TCS revenue increased by 10% in FY2025-26',
]

const VERDICT_LABEL: Record<string, { label: string; color: string }> = {
  SUPPORTED: { label: 'SUPPORTED', color: '#137333' },
  CONTRADICTED: { label: 'CONTRADICTED', color: '#c5221f' },
  PARTIALLY_SUPPORTED: { label: 'PARTIALLY SUPPORTED', color: '#b06000' },
  INSUFFICIENT_EVIDENCE: { label: 'INSUFFICIENT EVIDENCE', color: '#5f6368' },
  NOT_COMPARABLE: { label: 'NOT COMPARABLE', color: '#7b1fa2' },
  INVALID_CLAIM: { label: 'INVALID CLAIM', color: '#80868b' },
}

type TabKey = 'statements' | 'metrics' | 'claims' | 'audit'

export function FinancialIntelligenceWorkspace() {
  const [ticker, setTicker] = useState('RELIANCE')
  const [tab, setTab] = useState<TabKey>('statements')
  const [statementType, setStatementType] = useState<FinancialStatementType>('income_statement')
  const [basis, setBasis] = useState<'consolidated' | 'standalone'>('consolidated')
  const [includeQuarters, setIncludeQuarters] = useState(false)
  const [fy, setFy] = useState('FY2025-26')
  const [prevFy, setPrevFy] = useState('FY2024-25')

  const [coverage, setCoverage] = useState<FinancialCoverageResponse | null>(null)
  const [statement, setStatement] = useState<FinancialStatementResponse | null>(null)
  const [metrics, setMetrics] = useState<FinancialMetricsResponse | null>(null)
  const [facts, setFacts] = useState<FinancialFact[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const [claimText, setClaimText] = useState(SAMPLE_CLAIMS[0])
  const [claimLoading, setClaimLoading] = useState(false)
  const [claimResult, setClaimResult] = useState<ClaimVerifyResponse | null>(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    const effectiveStmt: FinancialStatementType =
      ticker === 'HDFCBANK' && statementType === 'cash_flow' ? 'banking' : statementType
    Promise.all([
      getFinancialCoverage(ticker),
      getFinancialStatement(ticker, effectiveStmt, basis, includeQuarters),
      getFinancialMetrics(ticker, fy, prevFy, basis),
      getFinancialFacts(ticker, basis),
    ])
      .then(([cov, stmt, met, fct]) => {
        if (!active) return
        setCoverage(cov)
        setStatement(stmt)
        setMetrics(met)
        setFacts(fct.facts)
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : 'Unable to load financial intelligence data.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [ticker, statementType, basis, includeQuarters, fy, prevFy])

  async function onVerifyClaim(e?: FormEvent, overrideClaim?: string) {
    if (e) e.preventDefault()
    const text = (overrideClaim ?? claimText).trim()
    if (text.length < 5) return
    setClaimLoading(true)
    setError('')
    try {
      const res = await verifyFinancialClaim({
        claim: text,
        ticker: overrideClaim ? undefined : ticker,
        financial_year: fy,
        comparison_year: prevFy,
        basis,
      })
      setClaimResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Claim verification failed.')
    } finally {
      setClaimLoading(false)
    }
  }

  const verdictStyle = claimResult ? VERDICT_LABEL[claimResult.verdict] : null

  return (
    <section id="financial-intelligence" className="panel" aria-labelledby="fi-heading">
      <div className="panel-head">
        <div>
          <p className="eyebrow">PHASE 2 · DETERMINISTIC DECIMAL ARITHMETIC · ₹0 LLM COST</p>
          <h2 id="fi-heading">Financial Intelligence &amp; Claim Verification</h2>
          <p className="muted small">
            Structured financial facts extracted from official filings with exact <code>Decimal</code> math,
            comparability guards, and transparent audit lineage.
          </p>
        </div>
        {coverage ? (
          <span className="tag" data-testid="coverage-badge">
            Coverage: {coverage.coverage_level.toUpperCase()} ({coverage.facts_extracted} facts)
          </span>
        ) : null}
      </div>

      {/* Controls */}
      <div
        className="rag-controls"
        style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '1rem', alignItems: 'end' }}
      >
        <label>
          Issuer
          <select value={ticker} onChange={(e) => setTicker(e.target.value)} aria-label="Select issuer">
            {ISSUERS.map((sym) => (
              <option key={sym} value={sym}>
                {sym}
              </option>
            ))}
          </select>
        </label>
        <label>
          Basis
          <select
            value={basis}
            onChange={(e) => setBasis(e.target.value as 'consolidated' | 'standalone')}
            aria-label="Reporting basis"
          >
            <option value="consolidated">Consolidated</option>
            <option value="standalone">Standalone</option>
          </select>
        </label>
        <label>
          Period
          <select value={fy} onChange={(e) => setFy(e.target.value)} aria-label="Financial year">
            <option value="FY2025-26">FY2025-26</option>
            <option value="FY2024-25">FY2024-25</option>
          </select>
        </label>
        <label>
          Prior
          <select value={prevFy} onChange={(e) => setPrevFy(e.target.value)} aria-label="Comparison year">
            <option value="FY2024-25">FY2024-25</option>
            <option value="FY2023-24">FY2023-24</option>
          </select>
        </label>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={includeQuarters}
            onChange={(e) => setIncludeQuarters(e.target.checked)}
          />
          Include quarters
        </label>
      </div>

      {/* Coverage notices */}
      {coverage && (coverage.source_notes.length > 0 || coverage.missing_gaps.length > 0) ? (
        <div className="muted small" style={{ marginBottom: '1rem', padding: '0.6rem 0.8rem', background: '#f8f9fa', borderRadius: 6 }}>
          {coverage.source_notes.map((n, i) => (
            <div key={`n-${i}`}>
              <strong>Basis note:</strong> {n}
            </div>
          ))}
          {coverage.missing_gaps.map((g, i) => (
            <div key={`g-${i}`} style={{ color: '#b06000' }}>
              <strong>Coverage gap:</strong> {g}
            </div>
          ))}
          {coverage.accounting_standards.length > 0 ? (
            <div>
              <strong>Accounting standard(s):</strong> {coverage.accounting_standards.join(', ')}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Tabs */}
      <div role="tablist" aria-label="Financial intelligence views" style={{ display: 'flex', gap: '0.5rem', marginBottom: '1rem', flexWrap: 'wrap' }}>
        {(
          [
            ['statements', 'A. Financial Statements'],
            ['metrics', 'B. Metric Analysis'],
            ['claims', 'C. Claim Verification'],
            ['audit', 'D. Evidence & Audit Trail'],
          ] as [TabKey, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={tab === key ? 'primary-button' : 'ghost-button'}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {error ? (
        <div className="error" role="alert">
          {error}
        </div>
      ) : null}
      {loading ? <div className="loading">Loading verified facts…</div> : null}

      {/* Tab A: Statements */}
      {tab === 'statements' && statement ? (
        <div>
          <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.75rem', flexWrap: 'wrap' }}>
            {(['income_statement', 'balance_sheet', 'cash_flow', 'banking'] as FinancialStatementType[]).map((st) => (
              <button
                key={st}
                type="button"
                className={statementType === st ? 'tag' : 'ghost-button'}
                onClick={() => setStatementType(st)}
              >
                {st.replace('_', ' ')}
              </button>
            ))}
          </div>
          {statement.warnings.map((w, i) => (
            <p key={i} className="small muted">
              {w}
            </p>
          ))}
          {statement.rows.length > 0 ? (
            <div style={{ overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Line Item (Extracted Fact)</th>
                    <th>Original Label</th>
                    <th>Unit</th>
                    {statement.periods.map((p) => (
                      <th key={p}>{p}</th>
                    ))}
                    <th>Standard</th>
                  </tr>
                </thead>
                <tbody>
                  {statement.rows.map((row) => (
                    <tr key={row.normalized_metric}>
                      <td>
                        <strong>{row.display_name}</strong>
                      </td>
                      <td className="small muted">{row.original_line_item}</td>
                      <td className="small">
                        {row.currency} ({row.unit})
                      </td>
                      {statement.periods.map((p) => (
                        <td key={p} title={row.fact_ids[p] ? `Fact ID: ${row.fact_ids[p]}` : 'Unavailable'}>
                          {row.period_raw_values[p] ?? <span className="muted">Unavailable</span>}
                        </td>
                      ))}
                      <td className="small">{row.accounting_standard}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="muted">No extracted facts available for this statement / basis combination.</p>
          )}
        </div>
      ) : null}

      {/* Tab B: Computed Metrics */}
      {tab === 'metrics' && metrics ? (
        <div>
          <p className="small muted">
            All metrics below are <strong>Calculated Metrics</strong> computed deterministically in Python{' '}
            <code>Decimal</code> (<code>llm_used = false</code>).
          </p>
          {metrics.warnings.map((w, i) => (
            <p key={i} className="small" style={{ color: '#b06000' }}>
              {w}
            </p>
          ))}
          {metrics.metrics.length > 0 ? (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '0.75rem' }}>
              {metrics.metrics.map((m) => (
                <article key={m.metric_id} className="card" style={{ padding: '0.85rem', border: '1px solid #e0e3e7', borderRadius: 8 }}>
                  <div className="small muted">
                    CALCULATED METRIC · v{m.formula_version}
                  </div>
                  <h3 style={{ margin: '0.25rem 0' }}>{m.display_name}</h3>
                  <div style={{ fontSize: '1.35rem', fontWeight: 700 }}>
                    {m.value !== null ? `${m.value} ${m.unit === 'percent' ? '%' : m.unit === 'ratio' ? 'x' : m.unit}` : 'Undefined'}
                  </div>
                  <div className="small muted" style={{ marginTop: '0.35rem' }}>
                    <code>{m.formula_expression}</code>
                  </div>
                  <div className="small muted">
                    Period: {m.reporting_period}
                    {m.comparison_period ? ` vs ${m.comparison_period}` : ''} · {m.consolidated_or_standalone}
                  </div>
                  <div className="small muted">Inputs: {m.input_fact_ids.join(', ')}</div>
                  {m.warnings.map((w, i) => (
                    <div key={i} className="small" style={{ color: '#b06000', marginTop: '0.25rem' }}>
                      {w}
                    </div>
                  ))}
                </article>
              ))}
            </div>
          ) : (
            <p className="muted">No computable metrics available for {ticker} ({fy} vs {prevFy}, {basis}).</p>
          )}
        </div>
      ) : null}

      {/* Tab C: Claim Verification */}
      {tab === 'claims' ? (
        <div>
          <form onSubmit={(e) => onVerifyClaim(e)} style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.75rem' }}>
            <input
              type="text"
              value={claimText}
              onChange={(e) => setClaimText(e.target.value)}
              placeholder="e.g. RELIANCE revenue increased by 30% in FY2025-26"
              style={{ flex: 1, minWidth: 260 }}
              aria-label="Financial claim to verify"
            />
            <button type="submit" className="primary-button" disabled={claimLoading}>
              {claimLoading ? 'Verifying…' : 'Verify claim'}
            </button>
          </form>
          <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', marginBottom: '1rem' }}>
            {SAMPLE_CLAIMS.map((sc) => (
              <button
                key={sc}
                type="button"
                className="ghost-button small"
                onClick={() => {
                  setClaimText(sc)
                  void onVerifyClaim(undefined, sc)
                }}
              >
                {sc}
              </button>
            ))}
          </div>

          {claimResult ? (
            <div style={{ border: '1px solid #d0d7de', borderRadius: 8, padding: '1rem' }} data-testid="claim-result">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
                <span
                  style={{
                    fontWeight: 700,
                    padding: '0.2rem 0.6rem',
                    borderRadius: 4,
                    color: '#fff',
                    background: verdictStyle?.color ?? '#5f6368',
                  }}
                >
                  {verdictStyle?.label ?? claimResult.verdict}
                </span>
                <span className="small muted">USER CLAIM · DETERMINISTIC VERIFICATION (llm_used: false)</span>
              </div>
              <p style={{ marginTop: '0.6rem' }}>
                <strong>Claim:</strong> {claimResult.claim}
              </p>
              <p>{claimResult.explanation}</p>
              {claimResult.formula ? (
                <p className="small muted">
                  <strong>Formula:</strong> <code>{claimResult.formula}</code>
                </p>
              ) : null}
              {claimResult.comparability_warnings.length > 0 ? (
                <div className="small" style={{ color: '#b06000', marginBottom: '0.5rem' }}>
                  <strong>Comparability warnings:</strong> {claimResult.comparability_warnings.join(' | ')}
                </div>
              ) : null}
              {claimResult.citations.length > 0 ? (
                <div className="small">
                  <strong>Supporting Filing Citations:</strong>
                  <ul>
                    {claimResult.citations.map((cit, i) => {
                      const href = safeUrl(cit.source_url)
                      return (
                        <li key={`${cit.document_id}-${i}`}>
                          {cit.document_id} (p.{cit.page ?? 'N/A'}, {cit.section}) — {cit.excerpt}{' '}
                          {href ? (
                            <a href={href} target="_blank" rel="noreferrer">
                              Official source ↗
                            </a>
                          ) : null}
                        </li>
                      )
                    })}
                  </ul>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Tab D: Evidence & Audit Trail */}
      {tab === 'audit' ? (
        <div style={{ overflowX: 'auto' }}>
          <p className="small muted">
            Showing {facts.length} verified extracted/normalized facts for <strong>{ticker}</strong> ({basis}).
            Raw filing value is always retained alongside normalized Decimal value.
          </p>
          <table className="data-table">
            <thead>
              <tr>
                <th>Fact ID</th>
                <th>Period</th>
                <th>Metric</th>
                <th>Raw Value</th>
                <th>Normalized Value</th>
                <th>Basis / Standard</th>
                <th>Source / Page</th>
                <th>Audit</th>
              </tr>
            </thead>
            <tbody>
              {facts.map((f) => {
                const href = safeUrl(f.source_document_url)
                return (
                  <tr key={f.fact_id}>
                    <td className="small">
                      <code>{f.fact_id}</code>
                    </td>
                    <td className="small">
                      {f.financial_year}
                      {f.fiscal_quarter ? ` ${f.fiscal_quarter}` : ''}
                    </td>
                    <td className="small">{f.normalized_metric}</td>
                    <td className="small">{f.raw_value}</td>
                    <td className="small">
                      {f.normalized_value} {f.unit} ({f.currency})
                    </td>
                    <td className="small">
                      {f.consolidated_or_standalone} / {f.accounting_standard}
                    </td>
                    <td className="small">
                      {href ? (
                        <a href={href} target="_blank" rel="noreferrer">
                          {f.document_id} p.{f.source_page ?? 'N/A'} ↗
                        </a>
                      ) : (
                        `${f.document_id} p.${f.source_page ?? 'N/A'}`
                      )}
                    </td>
                    <td className="small">{f.audit_status}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  )
}
