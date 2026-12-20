import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  getFactReviewQueue,
  getFinancialCoverage,
  getFinancialFacts,
  getFinancialMetrics,
  getFinancialStatement,
  submitFactReview,
  verifyFinancialClaim,
} from '../services/api'
import type {
  ClaimVerifyResponse,
  FactReviewAction,
  FactReviewQueueItem,
  FinancialCoverageResponse,
  FinancialFact,
  FinancialMetricsResponse,
  FinancialStatementResponse,
  FinancialStatementType,
  ReviewAuthMode,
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

type TabKey = 'statements' | 'metrics' | 'claims' | 'audit' | 'review' | 'coverage'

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

  const [reviewQueue, setReviewQueue] = useState<FactReviewQueueItem[]>([])
  const [reviewAuthMode, setReviewAuthMode] = useState<ReviewAuthMode>('disabled')
  const [reviewAuthNotice, setReviewAuthNotice] = useState(
    'Human review permissions are loading. Review data is shown in read-only mode.',
  )
  const [reviewWriteEnabled, setReviewWriteEnabled] = useState(false)
  const [reviewerId, setReviewerId] = useState('analyst-1')
  const [reviewReason, setReviewReason] = useState('Checked against official filing table')
  const [reviewCorrection, setReviewCorrection] = useState('')
  const [reviewMessage, setReviewMessage] = useState('')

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
      getFactReviewQueue(ticker),
    ])
      .then(([cov, stmt, met, fct, rev]) => {
        if (!active) return
        setCoverage(cov)
        setStatement(stmt)
        setMetrics(met)
        setFacts(fct.facts)
        setReviewQueue(rev.items)
        setReviewAuthMode(rev.auth_mode)
        setReviewAuthNotice(rev.auth_notice)
        setReviewWriteEnabled(Boolean(rev.write_enabled))
      })
      .catch((e) => {
        if (active) {
          setReviewWriteEnabled(false)
          setError(e instanceof Error ? e.message : 'Unable to load financial intelligence data.')
        }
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

  async function handleReview(fact: FactReviewQueueItem, action: FactReviewAction) {
    if (!reviewWriteEnabled) return
    setReviewMessage('')
    setError('')
    try {
      const payload: {
        action: FactReviewAction
        reviewer_id: string
        reason: string
        corrected_raw_value?: string
        corrected_metric?: string
        source_page_checked?: number
      } = {
        action,
        reviewer_id: reviewerId.trim() || 'analyst-1',
        reason: reviewReason.trim() || 'Manual review action',
        ...(fact.source_page ? { source_page_checked: fact.source_page } : {}),
      }
      if (action === 'correct_value') payload.corrected_raw_value = reviewCorrection.trim()
      if (action === 'correct_metric') payload.corrected_metric = reviewCorrection.trim()
      const rec = await submitFactReview(fact.fact_id, payload)
      setReviewMessage(
        `Saved ${rec.review_id}: ${rec.action} on ${rec.fact_id} (original raw value '${rec.original_raw_value}' preserved).`,
      )
      const [rev, cov] = await Promise.all([getFactReviewQueue(ticker), getFinancialCoverage(ticker)])
      setReviewQueue(rev.items)
      setReviewAuthMode(rev.auth_mode)
      setReviewAuthNotice(rev.auth_notice)
      setReviewWriteEnabled(Boolean(rev.write_enabled))
      setCoverage(cov)
    } catch (err) {
      setReviewMessage('')
      setError(err instanceof Error ? err.message : 'Unable to record review.')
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
            ['review', 'E. Human Fact Review'],
            ['coverage', 'F. Coverage Dashboard'],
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

      {/* Tab E: Human Fact Review Queue */}
      {tab === 'review' ? (
        <div>
          <p className="small muted">
            Human reviews append to an <strong>immutable SQLite audit log</strong>. Original extracted values are{' '}
            <strong>never overwritten</strong>.
          </p>
          <div
            role="status"
            data-testid="review-auth-notice"
            className="small"
            style={{
              padding: '0.6rem 0.8rem',
              borderRadius: 6,
              marginBottom: '0.75rem',
              border: `1px solid ${reviewWriteEnabled ? '#e37400' : '#d0d7de'}`,
              background: reviewWriteEnabled ? '#fff8e1' : '#f6f8fa',
              color: reviewWriteEnabled ? '#7a4900' : '#24292f',
            }}
          >
            <strong>
              {reviewWriteEnabled ? 'Local development write access' : 'Read-only mode'} ({reviewAuthMode}):
            </strong>{' '}
            {reviewAuthNotice}
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.75rem' }}>
            <input
              type="text"
              value={reviewerId}
              onChange={(e) => setReviewerId(e.target.value)}
              placeholder="Reviewer ID"
              aria-label="Reviewer ID"
              disabled={!reviewWriteEnabled}
            />
            <input
              type="text"
              value={reviewReason}
              onChange={(e) => setReviewReason(e.target.value)}
              placeholder="Verification note / reason"
              style={{ flex: 1, minWidth: 200 }}
              aria-label="Review reason"
              disabled={!reviewWriteEnabled}
            />
            <input
              type="text"
              value={reviewCorrection}
              onChange={(e) => setReviewCorrection(e.target.value)}
              placeholder="Correction (for value/metric)"
              aria-label="Correction input"
              disabled={!reviewWriteEnabled}
            />
          </div>
          {reviewMessage ? (
            <div className="small" style={{ color: '#137333', marginBottom: '0.6rem' }}>
              {reviewMessage}
            </div>
          ) : null}
          {reviewQueue.length === 0 ? (
            <p className="muted">No extracted facts queued for {ticker}.</p>
          ) : (
            <div style={{ display: 'grid', gap: '0.65rem' }}>
              {reviewQueue.slice(0, 30).map((f) => (
                <article
                  key={f.fact_id}
                  style={{ border: '1px solid #d0d7de', borderRadius: 8, padding: '0.75rem' }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.4rem' }}>
                    <strong>
                      {f.legal_issuer} · {f.normalized_metric} ({f.financial_year}
                      {f.fiscal_quarter ? ` ${f.fiscal_quarter}` : ''})
                    </strong>
                    <span className="tag">
                      {f.review_status ?? 'unreviewed'} · {f.human_verified ? 'Human Verified' : 'Unverified'}
                    </span>
                  </div>
                  <div className="small" style={{ marginTop: '0.3rem' }}>
                    Raw: <strong>{f.raw_value}</strong> | Normalized: <strong>{f.normalized_value} {f.unit} ({f.currency})</strong> |
                    Basis: {f.consolidated_or_standalone} | Standard: {f.accounting_standard} ({f.accounting_origin})
                    {f.human_corrected_value ? ` | Human correction: ${f.human_corrected_value}` : ''}
                    {f.human_corrected_metric ? ` | Metric correction: ${f.human_corrected_metric}` : ''}
                  </div>
                  <div className="small muted">
                    Source: {f.document_id} (p.{f.source_page ?? 'N/A'}, {f.table_or_section}) · Method: {f.extraction_method}
                  </div>
                  {f.supporting_passage ? (
                    <pre
                      className="small"
                      style={{ whiteSpace: 'pre-wrap', background: '#f8f9fa', padding: '0.45rem', borderRadius: 4, marginTop: '0.4rem' }}
                    >
                      {f.supporting_passage}
                    </pre>
                  ) : null}
                  <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap', marginTop: '0.45rem' }}>
                    <button
                      type="button"
                      className="tag"
                      disabled={!reviewWriteEnabled}
                      onClick={() => void handleReview(f, 'confirm')}
                    >
                      Confirm
                    </button>
                    <button
                      type="button"
                      className="ghost-button small"
                      disabled={!reviewWriteEnabled}
                      onClick={() => void handleReview(f, 'reject')}
                    >
                      Reject
                    </button>
                    <button
                      type="button"
                      className="ghost-button small"
                      disabled={!reviewWriteEnabled}
                      onClick={() => void handleReview(f, 'correct_value')}
                    >
                      Correct value
                    </button>
                    <button
                      type="button"
                      className="ghost-button small"
                      disabled={!reviewWriteEnabled}
                      onClick={() => void handleReview(f, 'correct_metric')}
                    >
                      Correct metric
                    </button>
                    <button
                      type="button"
                      className="ghost-button small"
                      disabled={!reviewWriteEnabled}
                      onClick={() => void handleReview(f, 'flag_ambiguous_unit')}
                    >
                      Flag unit
                    </button>
                    <button
                      type="button"
                      className="ghost-button small"
                      disabled={!reviewWriteEnabled}
                      onClick={() => void handleReview(f, 'flag_incorrect_period')}
                    >
                      Flag period
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}
        </div>
      ) : null}

      {/* Tab F: Coverage Dashboard */}
      {tab === 'coverage' && coverage ? (
        <div data-testid="coverage-dashboard">
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.75rem', marginBottom: '1rem' }}>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.75rem' }}>
              <div className="small muted">DOCUMENTS</div>
              <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>
                {coverage.documents_extracted} / {coverage.documents_registered}
              </div>
              <div className="small muted">{coverage.documents_missing_or_failed} missing/blocked</div>
            </div>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.75rem' }}>
              <div className="small muted">FACTS &amp; HUMAN VERIFICATION</div>
              <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>
                {coverage.human_verified_facts} / {coverage.facts_extracted}
              </div>
              <div className="small muted">{coverage.flagged_facts} flagged</div>
            </div>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.75rem' }}>
              <div className="small muted">OVERALL QUALITY SCORE</div>
              <div style={{ fontSize: '1.1rem', fontWeight: 700 }}>
                {coverage.overall_quality_score !== null ? coverage.overall_quality_score.toFixed(2) : 'Withheld (N/A)'}
              </div>
              <div className="small muted">{coverage.quality_score_reason}</div>
            </div>
          </div>
          <div className="small" style={{ display: 'grid', gap: '0.45rem' }}>
            <div>
              <strong>Supported formulas ({coverage.supported_formulas.length}):</strong>{' '}
              {coverage.supported_formulas.join(', ') || 'None'}
            </div>
            <div>
              <strong>Unsupported formulas ({coverage.unsupported_formulas.length}):</strong>{' '}
              {coverage.unsupported_formulas.join(', ') || 'None'}
            </div>
            <div>
              <strong>NOT_APPLICABLE formulas ({coverage.not_applicable_formulas.length}):</strong>{' '}
              {coverage.not_applicable_formulas.join(', ') || 'None'}
            </div>
            <div>
              <strong>Missing essential metrics ({coverage.missing_metrics.length}):</strong>{' '}
              {coverage.missing_metrics.join(', ') || 'None'}
            </div>
            <div>
              <strong>Last ingestion:</strong> {coverage.last_extracted_at ?? 'Never'}
            </div>
          </div>
          {Object.keys(coverage.period_coverage).length > 0 ? (
            <table className="data-table" style={{ marginTop: '0.75rem' }}>
              <thead>
                <tr>
                  <th>Period</th>
                  <th>Facts</th>
                  <th>Human Verified</th>
                  <th>Bases</th>
                  <th>Statements</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(coverage.period_coverage).map(([p, pc]) => (
                  <tr key={p}>
                    <td>{p}</td>
                    <td>{pc.facts_count}</td>
                    <td>{pc.human_verified}</td>
                    <td className="small">{pc.bases.join(', ')}</td>
                    <td className="small">{pc.statements.join(', ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
        </div>
      ) : null}
    </section>
  )
}
