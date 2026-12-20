import { useState } from 'react'
import {
  analyzeAssetRisk,
  analyzePortfolioRisk,
  comparePortfolioRebalancing,
  stressTestPortfolio,
  validatePortfolioVaR,
} from '../services/api'
import type {
  AssetRiskResponse,
  PortfolioHoldingInput,
  PortfolioRiskResponse,
  RebalanceComparisonItem,
  VaRBacktestResult,
} from '../types'

const DEFAULT_HOLDINGS: PortfolioHoldingInput[] = [
  { ticker: 'RELIANCE', weight: 0.225, sector: 'Energy & Conglomerate', industry: 'Diversified' },
  { ticker: 'HDFCBANK', weight: 0.225, sector: 'Financial Services', industry: 'Banking' },
  { ticker: 'INFY', weight: 0.225, sector: 'Information Technology', industry: 'IT Services' },
  { ticker: 'TCS', weight: 0.225, sector: 'Information Technology', industry: 'IT Services' },
]

type RiskTab = 'asset' | 'portfolio' | 'attribution' | 'stress' | 'validation'

export function RiskIntelligenceWorkspace() {
  const [tab, setTab] = useState<RiskTab>('asset')
  const [ticker, setTicker] = useState('RELIANCE')
  const [period, setPeriod] = useState<'1y' | '2y' | '5y'>('5y')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const [assetRes, setAssetRes] = useState<AssetRiskResponse | null>(null)
  const [portRes, setPortRes] = useState<PortfolioRiskResponse | null>(null)
  const [rebalRes, setRebalRes] = useState<RebalanceComparisonItem[]>([])
  const [costBps, setCostBps] = useState(10)
  const [cashRetPct, setCashRetPct] = useState(0)
  const [stressRes, setStressRes] = useState<Record<string, unknown> | null>(null)
  const [btRes, setBtRes] = useState<VaRBacktestResult | null>(null)

  async function runAsset() {
    setLoading(true)
    setError('')
    try {
      setAssetRes(await analyzeAssetRisk({ ticker, period, benchmark_ticker: '^NSEI' }))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Asset risk failed.')
    } finally {
      setLoading(false)
    }
  }

  async function runPortfolioAll() {
    setLoading(true)
    setError('')
    try {
      const [p, s, b, rb] = await Promise.all([
        analyzePortfolioRisk({ holdings: DEFAULT_HOLDINGS, cash_weight: 0.1, period, cov_estimator: 'ledoit_wolf' }),
        stressTestPortfolio({ holdings: DEFAULT_HOLDINGS, cash_weight: 0.1, period, reverse_stress_target_loss: 0.2 }),
        validatePortfolioVaR({ holdings: DEFAULT_HOLDINGS, cash_weight: 0.1, period, confidence_level: 0.95, method: 'historical' }),
        comparePortfolioRebalancing({
          holdings: DEFAULT_HOLDINGS,
          cash_weight: 0.1,
          period,
          annual_cash_return: cashRetPct / 100,
          transaction_cost_bps: costBps,
          slippage_bps: 0,
        }),
      ])
      setPortRes(p)
      setStressRes(s)
      setBtRes(b)
      setRebalRes(rb.comparisons)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Portfolio risk failed.')
    } finally {
      setLoading(false)
    }
  }

  const pct = (v: number | null | undefined, d = 2) => (v !== null && v !== undefined ? `${(v * 100).toFixed(d)}%` : '—')

  return (
    <section id="risk-intelligence" className="panel" aria-labelledby="ri4-heading">
      <div className="panel-head">
        <div>
          <p className="eyebrow">PHASE 4 · STATISTICAL RISK &amp; PORTFOLIO ATTRIBUTION · ₹0 LOCAL CPU</p>
          <h2 id="ri4-heading">Statistical Risk &amp; Portfolio Intelligence</h2>
          <p className="muted small">
            Historical volatility, VaR/CVaR, drawdowns, Ledoit-Wolf risk attribution, stress scenarios,
            and Kupiec/Christoffersen backtesting. <strong>Never</strong> guaranteed maximum losses.
          </p>
        </div>
      </div>

      <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap', alignItems: 'end', marginBottom: '0.9rem' }}>
        <label>
          Asset
          <select value={ticker} onChange={(e) => setTicker(e.target.value)}>
            {['RELIANCE', 'HDFCBANK', 'INFY', 'TCS', 'TMPV', 'TMCV'].map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <label>
          Window
          <select value={period} onChange={(e) => setPeriod(e.target.value as '1y' | '2y' | '5y')}>
            <option value="1y">1 year</option>
            <option value="2y">2 years</option>
            <option value="5y">5 years</option>
          </select>
        </label>
        <label>
          Txn Cost (bps)
          <input
            type="number"
            min="0"
            max="200"
            value={costBps}
            onChange={(e) => setCostBps(Number(e.target.value))}
            style={{ width: 72 }}
          />
        </label>
        <label>
          Cash Ret (%)
          <input
            type="number"
            min="0"
            max="15"
            step="0.5"
            value={cashRetPct}
            onChange={(e) => setCashRetPct(Number(e.target.value))}
            style={{ width: 72 }}
          />
        </label>
        <button type="button" className="primary-button" onClick={() => void runAsset()} disabled={loading}>
          Analyze Asset Risk
        </button>
        <button type="button" className="ghost-button" onClick={() => void runPortfolioAll()} disabled={loading}>
          Analyze 4-Stock + 10% Cash Portfolio
        </button>
      </div>

      <div role="tablist" style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap', marginBottom: '0.9rem' }}>
        {(
          [
            ['asset', 'A. Individual Asset Risk'],
            ['portfolio', 'B. Portfolio Overview'],
            ['attribution', 'C. Risk Attribution'],
            ['stress', 'D. Stress Testing'],
            ['validation', 'E. Model Validation'],
          ] as [RiskTab, string][]
        ).map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={tab === k}
            className={tab === k ? 'primary-button' : 'ghost-button'}
            onClick={() => setTab(k)}
          >
            {lbl}
          </button>
        ))}
      </div>

      {error ? <div className="error" role="alert">{error}</div> : null}
      {loading ? <div className="loading">Computing statistical risk &amp; backtests…</div> : null}

      {/* Tab A: Individual Asset */}
      {tab === 'asset' && assetRes ? (
        <div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '0.6rem', marginBottom: '0.8rem' }}>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.65rem' }}>
              <div className="small muted">ANN. VOLATILITY</div>
              <strong style={{ fontSize: '1.2rem' }}>{pct(assetRes.volatility.annualized_volatility)}</strong>
              <div className="small muted">EWMA: {pct(assetRes.volatility.ewma_annualized)}</div>
            </div>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.65rem' }}>
              <div className="small muted">MAX DRAWDOWN</div>
              <strong style={{ fontSize: '1.2rem' }}>{pct(assetRes.downside.max_drawdown)}</strong>
              <div className="small muted">Max dur: {assetRes.downside.max_drawdown_duration_sessions}d</div>
            </div>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.65rem' }}>
              <div className="small muted">BETA VS ^NSEI</div>
              <strong style={{ fontSize: '1.2rem' }}>{assetRes.risk_adjusted.beta?.toFixed(2) ?? '—'}</strong>
              <div className="small muted">Skew: {assetRes.distribution.skewness ?? '—'}</div>
            </div>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.65rem' }}>
              <div className="small muted">EXCESS KURTOSIS</div>
              <strong style={{ fontSize: '1.2rem' }}>{assetRes.distribution.excess_kurtosis ?? '—'}</strong>
              <div className="small muted">n={assetRes.provenance.observations} obs</div>
            </div>
          </div>
          <table className="data-table">
            <thead>
              <tr>
                <th>Horizon</th>
                <th>Conf.</th>
                <th>Hist. VaR (Loss)</th>
                <th>Gaussian VaR</th>
                <th>Student-t VaR</th>
                <th>EWMA VaR</th>
                <th>Hist. CVaR (ES)</th>
              </tr>
            </thead>
            <tbody>
              {assetRes.var_cvar.map((v, i) => (
                <tr key={i}>
                  <td>{v.horizon_days}d</td>
                  <td>{(v.confidence_level * 100).toFixed(0)}%</td>
                  <td>{pct(v.historical_var)}</td>
                  <td>{pct(v.gaussian_var)}</td>
                  <td>{pct(v.student_t_var)}</td>
                  <td>{pct(v.ewma_var)}</td>
                  <td><strong>{pct(v.historical_cvar)}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small muted" style={{ marginTop: '0.5rem' }}>
            Source: {assetRes.provenance.provider} ({assetRes.provenance.start_date} → {assetRes.provenance.end_date}) ·
            Calendar: <code>{assetRes.provenance.calendar_version}</code> ·
            {assetRes.warnings.join(' ')}
          </p>
        </div>
      ) : null}

      {/* Tab B: Portfolio Overview */}
      {tab === 'portfolio' && portRes ? (
        <div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '0.6rem', marginBottom: '0.8rem' }}>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.65rem' }}>
              <div className="small muted">PORTFOLIO VOL (ANN.)</div>
              <strong style={{ fontSize: '1.2rem' }}>{pct(portRes.portfolio_volatility_annualized)}</strong>
            </div>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.65rem' }}>
              <div className="small muted">MAX DRAWDOWN</div>
              <strong style={{ fontSize: '1.2rem' }}>{pct(portRes.downside.max_drawdown)}</strong>
            </div>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.65rem' }}>
              <div className="small muted">HHI / EFFECTIVE N</div>
              <strong style={{ fontSize: '1.2rem' }}>
                {portRes.concentration.hhi_equity.toFixed(3)} / {portRes.concentration.effective_num_positions.toFixed(2)}
              </strong>
            </div>
            <div style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.65rem' }}>
              <div className="small muted">CASH / RECONCILED</div>
              <strong style={{ fontSize: '1.2rem' }}>
                {pct(portRes.cash_weight, 0)} / {portRes.reconciled ? 'YES' : 'NO'}
              </strong>
            </div>
          </div>
          <p className="small muted">{portRes.concentration.note} Complete-case sessions: {portRes.covariance.complete_case_observations}.</p>
          {rebalRes.length > 0 ? (
            <table className="data-table" style={{ marginTop: '0.75rem' }}>
              <thead>
                <tr>
                  <th>Construction Mode</th>
                  <th>Rebalances</th>
                  <th>Ann. Turnover</th>
                  <th>Gross Return</th>
                  <th>Net Return</th>
                  <th>Net Vol</th>
                  <th>Net Max DD</th>
                </tr>
              </thead>
              <tbody>
                {rebalRes.map((rb) => (
                  <tr key={rb.mode}>
                    <td title={rb.implied_rebalancing_assumption}><strong>{rb.mode}</strong></td>
                    <td>{rb.rebalance_events}</td>
                    <td>{pct(rb.annualized_turnover, 1)}</td>
                    <td>{pct(rb.gross.total_return)}</td>
                    <td>{pct(rb.net.total_return)}</td>
                    <td>{pct(rb.net.annualized_volatility)}</td>
                    <td>{pct(rb.net.max_drawdown)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
        </div>
      ) : null}

      {/* Tab C: Attribution & Correlation */}
      {tab === 'attribution' && portRes ? (
        <div style={{ overflowX: 'auto' }}>
          <p className="small muted">
            Estimator: <code>{portRes.covariance.estimator}</code>
            {portRes.covariance.shrinkage_coefficient !== null
              ? ` (Ledoit-Wolf shrinkage=${portRes.covariance.shrinkage_coefficient})`
              : ''}
            {' '}· Σ CCR = {portRes.contributions_sum.toFixed(6)} vs σ_p = {portRes.portfolio_volatility_annualized.toFixed(6)} (diff={portRes.reconciliation_diff.toExponential(2)})
          </p>
          <table className="data-table">
            <thead>
              <tr>
                <th>Ticker</th>
                <th>Weight</th>
                <th>Sector</th>
                <th>Marginal CR</th>
                <th>Component CR</th>
                <th>% of Total Vol</th>
              </tr>
            </thead>
            <tbody>
              {portRes.contributions.map((c) => (
                <tr key={c.ticker}>
                  <td><strong>{c.ticker}</strong></td>
                  <td>{pct(c.weight, 1)}</td>
                  <td className="small">{c.sector}</td>
                  <td>{c.marginal_contribution.toFixed(4)}</td>
                  <td>{c.component_contribution.toFixed(4)}</td>
                  <td>{c.pct_contribution.toFixed(2)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {/* Tab D: Stress Testing */}
      {tab === 'stress' && stressRes ? (
        <div className="small">
          <pre style={{ whiteSpace: 'pre-wrap', background: '#f8f9fa', padding: '0.7rem', borderRadius: 6 }}>
            {JSON.stringify(stressRes, null, 2)}
          </pre>
        </div>
      ) : null}

      {/* Tab E: Model Validation (VaR / ES Backtesting — full statistical interpretation, NO green "PASS" badge) */}
      {tab === 'validation' && btRes ? (
        <div className="small" style={{ display: 'grid', gap: '0.4rem' }}>
          <div>
            <strong>Method:</strong> {btRes.method} · <strong>Confidence:</strong> {(btRes.confidence_level * 100).toFixed(0)}% ·
            <strong> α =</strong> {btRes.significance_level ?? 0.05} ·
            <strong> Sessions:</strong> {btRes.observations} · <strong>Exceptions:</strong> {btRes.exception_count} (expected {btRes.expected_exceptions})
          </div>
          <div>
            <strong>Kupiec Unconditional Coverage (p={btRes.kupiec_pvalue ?? 'N/A'}):</strong>{' '}
            {btRes.kupiec_interpretation || 'See p-value.'}
          </div>
          <div>
            <strong>Christoffersen Independence (p={btRes.christoffersen_pvalue ?? 'N/A'}):</strong>{' '}
            {btRes.christoffersen_interpretation || 'See p-value.'}
          </div>
          <div>
            <strong>Conditional Coverage (p={btRes.conditional_coverage_pvalue ?? 'N/A'}):</strong>{' '}
            {btRes.conditional_coverage_interpretation || 'See p-value.'}
          </div>
          <div>
            <strong>ES Acerbi-Szekely Z2 ({btRes.es_z2_stat ?? 'N/A'}, bootstrap p={btRes.es_z2_pvalue ?? 'N/A'}):</strong>{' '}
            {btRes.es_interpretation || btRes.es_note}
          </div>
          {btRes.es_expected_tail_loss !== null && btRes.es_expected_tail_loss !== undefined ? (
            <div className="muted">
              Tail obs: {btRes.es_tail_observations} · Avg expected ES: {pct(btRes.es_expected_tail_loss)} · Avg realized tail loss: {pct(btRes.es_realized_tail_loss)}
            </div>
          ) : null}
          {btRes.low_power_warning ? <p style={{ color: '#b06000' }}>{btRes.low_power_warning}</p> : null}
        </div>
      ) : null}
    </section>
  )
}
