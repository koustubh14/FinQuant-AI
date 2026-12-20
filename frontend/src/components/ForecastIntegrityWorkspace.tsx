import { useState } from 'react'
import type { FormEvent } from 'react'
import { getLatestForecastEvaluation, validateForecastIntegrity } from '../services/api'
import type {
  ForecastTargetType,
  ForecastValidationMode,
  ForecastValidationResponse,
} from '../types'

const UNIVERSE = ['RELIANCE', 'HDFCBANK', 'INFY', 'TCS', 'TMPV', 'TMCV', 'AAPL']

const TRUST_COLOR: Record<string, string> = {
  OUTPERFORMS_BASELINE: '#137333',
  BASELINE_ONLY: '#1a73e8',
  NO_DEMONSTRATED_EDGE: '#b06000',
  INSUFFICIENT_DATA: '#5f6368',
  VALIDATION_FAILED: '#c5221f',
}

export function ForecastIntegrityWorkspace() {
  const [ticker, setTicker] = useState('RELIANCE')
  const [target, setTarget] = useState<ForecastTargetType>('adjusted_price')
  const [horizon, setHorizon] = useState<1 | 5 | 20 | 60>(5)
  const [mode, setMode] = useState<ForecastValidationMode>('expanding')
  const [period, setPeriod] = useState<'1y' | '2y' | '5y'>('5y')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<ForecastValidationResponse | null>(null)

  async function runValidation(e?: FormEvent) {
    if (e) e.preventDefault()
    setLoading(true)
    setError('')
    try {
      const res = await validateForecastIntegrity({
        ticker,
        target,
        horizon,
        validation_mode: mode,
        period,
      })
      setResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Forecast validation failed.')
    } finally {
      setLoading(false)
    }
  }

  async function loadLatest() {
    setLoading(true)
    setError('')
    try {
      const res = await getLatestForecastEvaluation(ticker)
      setResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No persisted evaluation found yet.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <section id="forecast-integrity" className="panel" aria-labelledby="fi3-heading">
      <div className="panel-head">
        <div>
          <p className="eyebrow">PHASE 3 · WALK-FORWARD VALIDATION · ₹0 CPU STATISTICAL MODELS</p>
          <h2 id="fi3-heading">Forecast Integrity &amp; Statistical Validation</h2>
          <p className="muted small">
            Determines whether candidate time-series models show genuine out-of-sample predictive value
            over naive baselines. Unvalidated forecasts are <strong>never</strong> investment recommendations.
          </p>
        </div>
        {result ? (
          <span
            style={{
              fontWeight: 700,
              fontSize: '0.78rem',
              padding: '0.3rem 0.65rem',
              borderRadius: 4,
              color: '#fff',
              background: TRUST_COLOR[result.overall_trust_status] ?? '#5f6368',
            }}
          >
            {result.overall_trust_status}
          </span>
        ) : null}
      </div>

      {/* A. Configuration */}
      <form
        onSubmit={runValidation}
        style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', alignItems: 'end', marginBottom: '1rem' }}
      >
        <label>
          Instrument
          <select value={ticker} onChange={(e) => setTicker(e.target.value)}>
            {UNIVERSE.map((u) => (
              <option key={u} value={u}>
                {u}
              </option>
            ))}
          </select>
        </label>
        <label>
          Target
          <select value={target} onChange={(e) => setTarget(e.target.value as ForecastTargetType)}>
            <option value="adjusted_price">Adjusted price level</option>
            <option value="log_return">Log returns</option>
            <option value="volatility">Volatility (20d ann.)</option>
          </select>
        </label>
        <label>
          Horizon
          <select value={horizon} onChange={(e) => setHorizon(Number(e.target.value) as 1 | 5 | 20 | 60)}>
            <option value={1}>1 trading day</option>
            <option value={5}>5 trading days</option>
            <option value={20}>20 trading days</option>
            <option value={60}>60 trading days</option>
          </select>
        </label>
        <label>
          Validation
          <select value={mode} onChange={(e) => setMode(e.target.value as ForecastValidationMode)}>
            <option value="expanding">Expanding window</option>
            <option value="rolling">Rolling window</option>
            <option value="holdout">Chronological holdout</option>
          </select>
        </label>
        <label>
          History
          <select value={period} onChange={(e) => setPeriod(e.target.value as '1y' | '2y' | '5y')}>
            <option value="1y">1 year</option>
            <option value="2y">2 years</option>
            <option value="5y">5 years</option>
          </select>
        </label>
        <button type="submit" className="primary-button" disabled={loading}>
          {loading ? 'Validating…' : 'Run walk-forward'}
        </button>
        <button type="button" className="ghost-button" onClick={() => void loadLatest()} disabled={loading}>
          Load latest
        </button>
      </form>

      {error ? (
        <div className="error" role="alert">
          {error}
        </div>
      ) : null}

      {result ? (
        <div style={{ display: 'grid', gap: '1rem' }}>
          {/* E. Model Trust Status headline */}
          <div style={{ border: '1px solid #d0d7de', borderRadius: 8, padding: '0.85rem', background: '#f8f9fa' }}>
            <strong>Conclusion:</strong> {result.headline_conclusion}
            <div className="small muted" style={{ marginTop: '0.3rem' }}>
              Run ID: <code>{result.run_id}</code> · Origins evaluated: <strong>{result.origins_evaluated}</strong> (
              {result.holdout_origins} holdout) · Baseline: <code>{result.baseline_model}</code> · Data:{' '}
              {result.data_quality.observations} obs ({result.data_quality.start_date} → {result.data_quality.end_date}) ·
              SHA-256: <code>{result.data_quality.provenance?.data_sha256.slice(0, 12) ?? 'N/A'}</code> ·
              Calendar: <code>{result.calendar_version ?? 'nse-cal-2024-2027-v1'}</code>
            </div>
            {result.data_adjustment_note ? (
              <div className="small muted" style={{ marginTop: '0.2rem' }}>
                <strong>Adjustment basis:</strong> {result.data_adjustment_note}
              </div>
            ) : null}
            {result.sample_size_warning ? (
              <div className="small" style={{ color: '#b06000', marginTop: '0.25rem' }}>
                <strong>Sample warning:</strong> {result.sample_size_warning}
              </div>
            ) : null}
            {result.corporate_action_warnings && result.corporate_action_warnings.length > 0 ? (
              <div className="small" style={{ color: '#7b1fa2', marginTop: '0.25rem' }}>
                <strong>Corporate actions:</strong> {result.corporate_action_warnings.join(' | ')}
              </div>
            ) : null}
          </div>

          {/* C. Validation Report Table */}
          {result.model_results.length > 0 ? (
            <div style={{ overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Model</th>
                    <th>Trust Status</th>
                    <th>MAE</th>
                    <th>RMSE</th>
                    <th>{result.target === 'adjusted_price' ? 'MASE' : result.target === 'log_return' ? 'Dir Acc' : 'QLIKE'}</th>
                    <th>80% / 95% PI Cov.</th>
                    <th>DM p (Holm) / 95% CI</th>
                  </tr>
                </thead>
                <tbody>
                  {result.model_results.map((r) => {
                    const mae =
                      r.price_metrics?.mae ?? r.return_metrics?.mae ?? r.volatility_metrics?.mae ?? null
                    const rmse =
                      r.price_metrics?.rmse ?? r.return_metrics?.rmse ?? r.volatility_metrics?.rmse ?? null
                    const extra =
                      r.price_metrics?.mase ??
                      r.return_metrics?.directional_accuracy ??
                      r.volatility_metrics?.qlike ??
                      null
                    return (
                      <tr key={r.model}>
                        <td>
                          <strong>{r.model}</strong> {r.is_baseline ? <span className="small muted">(baseline)</span> : null}
                        </td>
                        <td className="small" style={{ fontWeight: 600, color: TRUST_COLOR[r.trust_status] }}>
                          {r.trust_status}
                        </td>
                        <td className="small">{mae !== null ? mae.toFixed(4) : '—'}</td>
                        <td className="small">{rmse !== null ? rmse.toFixed(4) : '—'}</td>
                        <td className="small">{extra !== null ? extra.toFixed(4) : '—'}</td>
                        <td className="small">
                          {r.interval_metrics
                            ? `${(r.interval_metrics.coverage_80 * 100).toFixed(1)}% / ${(r.interval_metrics.coverage_95 * 100).toFixed(1)}%`
                            : '—'}
                        </td>
                        <td className="small">
                          {r.dm_test?.holm_adjusted_p_value !== null && r.dm_test?.holm_adjusted_p_value !== undefined
                            ? `${r.dm_test.holm_adjusted_p_value.toFixed(4)}${r.dm_test.improvement_ci_95 ? ` [${r.dm_test.improvement_ci_95[0].toFixed(2)}, ${r.dm_test.improvement_ci_95[1].toFixed(2)}]` : ''}`
                            : '—'}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : null}

          {/* B. Forward Forecast with Prediction Intervals */}
          {result.forward_forecast.length > 0 ? (
            <div>
              <h3>Forward Forecast &amp; Residual-Based Uncertainty (Research Only)</h3>
              <div style={{ overflowX: 'auto' }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Step</th>
                      <th>Est. Target Date</th>
                      <th>Point Forecast</th>
                      <th>80% Interval</th>
                      <th>95% Interval</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.forward_forecast.slice(0, 10).map((fp) => (
                      <tr key={fp.step}>
                        <td>+{fp.step}d</td>
                        <td className="small">{fp.target_date_estimate}</td>
                        <td>{fp.predicted.toFixed(4)}</td>
                        <td className="small">
                          [{fp.lower_80?.toFixed(2)}, {fp.upper_80?.toFixed(2)}]
                        </td>
                        <td className="small">
                          [{fp.lower_95?.toFixed(2)}, {fp.upper_95?.toFixed(2)}]
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {/* D. Diagnostics & Regime Breakdown */}
          {result.model_results[0]?.diagnostics ? (
            <div className="small" style={{ border: '1px solid #e0e3e7', borderRadius: 8, padding: '0.75rem' }}>
              <strong>Diagnostics ({result.model_results[0].model}):</strong>{' '}
              Ljung-Box p={result.model_results[0].diagnostics.ljung_box_pvalue ?? 'N/A'} |{' '}
              ARCH-LM p={result.model_results[0].diagnostics.arch_lm_pvalue ?? 'N/A'} |{' '}
              VR(2)={result.model_results[0].diagnostics.variance_ratio_q2 ?? 'N/A'} |{' '}
              CUSUM break={result.model_results[0].diagnostics.structural_break_flag ? 'YES' : 'no'} |{' '}
              Lag-1 error persist.={result.model_results[0].diagnostics.lag1_error_persistence ?? 'N/A'}
              <div className="muted" style={{ marginTop: '0.25rem' }}>
                {result.model_results[0].diagnostics.ljung_box_note} {result.model_results[0].diagnostics.stationarity_note}
              </div>
              {result.model_results[0].calibration_comparison &&
              result.model_results[0].calibration_comparison.length > 0 ? (
                <div style={{ marginTop: '0.45rem' }}>
                  <strong>Interval calibration ({result.model_results[0].model}):</strong>{' '}
                  {result.model_results[0].calibration_comparison
                    .filter((c) => c.n > 0)
                    .map(
                      (c) =>
                        `${c.method} (n=${c.n}, 95%=${((c.coverage_95 ?? 0) * 100).toFixed(1)}% CI [${((c.coverage_95_ci_95?.[0] ?? 0) * 100).toFixed(0)}–${((c.coverage_95_ci_95?.[1] ?? 0) * 100).toFixed(0)}%], IS95=${c.interval_score_95?.toFixed(2)})`,
                    )
                    .join(' · ')}
                </div>
              ) : null}
              {result.model_results[0].regimes.length > 0 ? (
                <div style={{ marginTop: '0.4rem' }}>
                  <strong>Point-in-time regimes:</strong>{' '}
                  {result.model_results[0].regimes
                    .map((rg) => `${rg.regime} (n=${rg.n}${rg.underpowered ? ', underpowered' : ''}, RMSE=${rg.rmse?.toFixed(2)})`)
                    .join(' · ')}
                </div>
              ) : null}
            </div>
          ) : null}

          {/* Limitations */}
          <div className="small muted">
            <strong>Limitations &amp; Disclaimers:</strong>
            <ul>
              {result.limitations.map((lim, i) => (
                <li key={i}>{lim}</li>
              ))}
            </ul>
          </div>
        </div>
      ) : null}
    </section>
  )
}
