import { useState } from 'react'
import type { FormEvent } from 'react'
import { Dashboard } from '../components/Dashboard'
import { ForecastIntegrityWorkspace } from '../components/ForecastIntegrityWorkspace'
import { RiskIntelligenceWorkspace } from '../components/RiskIntelligenceWorkspace'
import { analyze } from '../services/api'
import type { Analysis } from '../types'

export function QuantLabPage({ defaultTicker }: { defaultTicker?: string }) {
  const [symbol, setSymbol] = useState(defaultTicker ? `${defaultTicker}.NS` : 'RELIANCE.NS')
  const [period, setPeriod] = useState('2y')
  const [horizon, setHorizon] = useState(30)
  const [rf, setRf] = useState(0)
  const [result, setResult] = useState<Analysis | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const run = async (e: FormEvent) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      const data = await analyze(symbol, period, horizon, false, rf / 100)
      setResult(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to complete quantitative analysis.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div>
      <div className="markets-hero">
        <div>
          <p className="eyebrow">QUANT LAB · PYTHON-OWNED CALCULATIONS</p>
          <h1>Quantitative &amp; Statistical Validation</h1>
          <p>
            Returns, volatility, Sharpe, Sortino, drawdown, historical VaR, Expected Shortfall, and chronological walk-forward validation.
            Python numbers are authoritative; signal agreement is not a probability of success.
          </p>
        </div>
      </div>

      <form className="search-panel" onSubmit={run}>
        <label style={{ flex: '1 1 180px' }}>
          Symbol
          <input required maxLength={80} value={symbol} onChange={(e) => setSymbol(e.target.value)} placeholder="e.g. RELIANCE.NS" />
        </label>
        <label>
          History
          <select value={period} onChange={(e) => setPeriod(e.target.value)}>
            <option value="1y">1 year</option>
            <option value="2y">2 years</option>
            <option value="5y">5 years</option>
          </select>
        </label>
        <label>
          Horizon
          <select value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>
            <option value={5}>5 sessions</option>
            <option value={10}>10 sessions</option>
            <option value={30}>30 sessions</option>
            <option value={60}>60 sessions</option>
          </select>
        </label>
        <label>
          Risk-free %
          <input type="number" min="0" max="30" step="0.1" value={rf} onChange={(e) => setRf(Number(e.target.value))} style={{ width: 90 }} />
        </label>
        <button type="submit" className="btn btn-primary" disabled={loading}>
          {loading ? 'Analyzing…' : 'Run Quantitative Diagnostics'}
        </button>
      </form>

      {error ? <div className="error-box" role="alert">{error}</div> : null}
      {loading ? <div className="loading">Running statistical diagnostics and chronological validation…</div> : null}
      {result ? <Dashboard data={result} /> : null}

      <ForecastIntegrityWorkspace />
      <RiskIntelligenceWorkspace />
    </div>
  )
}
