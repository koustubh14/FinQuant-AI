import { Plus, Scale, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import {
  analyzeAssetRisk,
  analyzePortfolioRisk,
  comparePortfolioRebalancing,
  stressTestPortfolio,
  validatePortfolioVaR,
} from '../services/api'
import { useThemeColors } from '../theme/ThemeProvider'
import type {
  AssetRiskResponse,
  PortfolioHoldingInput,
  PortfolioRiskResponse,
  RebalanceComparisonItem,
  SecuritySummary,
  VaRBacktestResult,
} from '../types'
import { SecuritySelector } from './SecuritySelector'

export interface DraftHolding {
  security_id: string
  ticker: string
  legal_name: string
  isin: string | null
  exchange: 'NSE' | 'BSE'
  available_exchanges: Array<'NSE' | 'BSE'>
  market_segment: 'MAINBOARD' | 'SME'
  weight_pct: number
  sector: string
  industry: string
  in_research_corpus: boolean
}

const DRAFT_STORAGE_KEY = 'finquant-portfolio-draft-v1'
const MAX_HOLDINGS = 30
const MIN_HOLDINGS = 2
const PIE_COLORS = ['#2563EB', '#10B981', '#F59E0B', '#8B5CF6', '#EC4899', '#06B6D4', '#EF4444', '#84CC16', '#F97316', '#6366F1']

const SAMPLE_TEMPLATE: DraftHolding[] = [
  {
    security_id: 'SEC-IN-INE002A01018',
    ticker: 'RELIANCE',
    legal_name: 'Reliance Industries Limited',
    isin: 'INE002A01018',
    exchange: 'NSE',
    available_exchanges: ['NSE'],
    market_segment: 'MAINBOARD',
    weight_pct: 30,
    sector: 'Energy & Conglomerate',
    industry: 'Oil to Chemicals, Retail & Digital Services',
    in_research_corpus: true,
  },
  {
    security_id: 'SEC-IN-INE040A01034',
    ticker: 'HDFCBANK',
    legal_name: 'HDFC Bank Limited',
    isin: 'INE040A01034',
    exchange: 'NSE',
    available_exchanges: ['NSE'],
    market_segment: 'MAINBOARD',
    weight_pct: 30,
    sector: 'Financial Services',
    industry: 'Private Sector Banking',
    in_research_corpus: true,
  },
  {
    security_id: 'SEC-IN-INE009A01021',
    ticker: 'INFY',
    legal_name: 'Infosys Limited',
    isin: 'INE009A01021',
    exchange: 'NSE',
    available_exchanges: ['NSE'],
    market_segment: 'MAINBOARD',
    weight_pct: 30,
    sector: 'Information Technology',
    industry: 'IT Services & Consulting',
    in_research_corpus: true,
  },
]

export function validatePortfolioDraft(holdings: DraftHolding[], cashPct: number): {
  valid: boolean
  equityTotal: number
  totalPct: number
  unallocatedPct: number
  errors: string[]
} {
  const errors: string[] = []
  if (cashPct < 0 || cashPct > 100 || !Number.isFinite(cashPct)) {
    errors.push('Cash allocation must be between 0% and 100%.')
  }
  if (holdings.length < MIN_HOLDINGS) {
    errors.push(`Add at least ${MIN_HOLDINGS} securities to run portfolio risk analytics.`)
  }
  if (holdings.length > MAX_HOLDINGS) {
    errors.push(`Maximum ${MAX_HOLDINGS} holdings supported per portfolio analysis.`)
  }
  const seen = new Set<string>()
  let equityTotal = 0
  for (const h of holdings) {
    const key = `${h.security_id}:${h.exchange}`
    if (seen.has(key)) {
      errors.push(`Duplicate listing detected: ${h.ticker} (${h.exchange}).`)
    }
    seen.add(key)
    if (!Number.isFinite(h.weight_pct) || h.weight_pct < 0) {
      errors.push(`Weight for ${h.ticker} cannot be negative.`)
    } else if (h.weight_pct === 0) {
      errors.push(`Weight for ${h.ticker} must be greater than 0% (or remove it).`)
    }
    equityTotal += Number.isFinite(h.weight_pct) ? h.weight_pct : 0
  }
  const totalPct = Math.round((equityTotal + (Number.isFinite(cashPct) ? cashPct : 0)) * 100) / 100
  const unallocatedPct = Math.round((100 - totalPct) * 100) / 100
  if (Math.abs(totalPct - 100) > 0.05) {
    errors.push(`Equity (${equityTotal.toFixed(2)}%) + Cash (${cashPct.toFixed(2)}%) = ${totalPct.toFixed(2)}%. Total must equal 100%.`)
  }
  return {
    valid: errors.length === 0,
    equityTotal: Math.round(equityTotal * 100) / 100,
    totalPct,
    unallocatedPct,
    errors,
  }
}

type RiskTab = 'asset' | 'portfolio' | 'attribution' | 'stress' | 'validation'

interface AnalyzedSnapshot {
  holdings: PortfolioHoldingInput[]
  cash_weight: number
  period: string
}

function loadDraftFromStorage(): { holdings: DraftHolding[]; cashPct: number } {
  try {
    const raw = window.localStorage.getItem(DRAFT_STORAGE_KEY)
    if (!raw) return { holdings: [], cashPct: 0 }
    const parsed = JSON.parse(raw) as { holdings?: DraftHolding[]; cashPct?: number }
    return {
      holdings: Array.isArray(parsed.holdings) ? parsed.holdings : [],
      cashPct: typeof parsed.cashPct === 'number' && Number.isFinite(parsed.cashPct) ? parsed.cashPct : 0,
    }
  } catch {
    return { holdings: [], cashPct: 0 }
  }
}

export function RiskIntelligenceWorkspace() {
  const colors = useThemeColors()
  const initial = useMemo(() => loadDraftFromStorage(), [])
  const [tab, setTab] = useState<RiskTab>('portfolio')

  // Individual Asset Risk state (searchable across full NSE/BSE security master)
  const [selectedAsset, setSelectedAsset] = useState<SecuritySummary | null>(null)
  const [assetTicker, setAssetTicker] = useState('RELIANCE')
  const [assetExchange, setAssetExchange] = useState<'NSE' | 'BSE'>('NSE')

  // Dynamic Portfolio Builder state
  const [holdings, setHoldings] = useState<DraftHolding[]>(initial.holdings)
  const [cashPct, setCashPct] = useState<number>(initial.cashPct)
  const [period, setPeriod] = useState<'1y' | '2y' | '5y'>('5y')
  const [costBps, setCostBps] = useState(10)
  const [cashRetPct, setCashRetPct] = useState(0)

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [builderMsg, setBuilderMsg] = useState('')

  const [assetRes, setAssetRes] = useState<AssetRiskResponse | null>(null)
  const [portRes, setPortRes] = useState<PortfolioRiskResponse | null>(null)
  const [rebalRes, setRebalRes] = useState<RebalanceComparisonItem[]>([])
  const [stressRes, setStressRes] = useState<Record<string, unknown> | null>(null)
  const [btRes, setBtRes] = useState<VaRBacktestResult | null>(null)
  const [lastAnalyzed, setLastAnalyzed] = useState<AnalyzedSnapshot | null>(null)

  useEffect(() => {
    try {
      window.localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify({ holdings, cashPct }))
    } catch {
      // ignore storage quota errors
    }
  }, [holdings, cashPct])

  const validation = useMemo(() => validatePortfolioDraft(holdings, cashPct), [holdings, cashPct])

  const pieData = useMemo(() => {
    const items = holdings
      .filter((h) => h.weight_pct > 0)
      .map((h) => ({ name: `${h.ticker} (${h.exchange})`, value: Number(h.weight_pct.toFixed(2)) }))
    if (cashPct > 0) {
      items.push({ name: 'Cash', value: Number(cashPct.toFixed(2)) })
    }
    if (validation.unallocatedPct > 0.05) {
      items.push({ name: 'Unallocated', value: Number(validation.unallocatedPct.toFixed(2)) })
    }
    return items
  }, [holdings, cashPct, validation.unallocatedPct])

  function addHolding(sec: SecuritySummary) {
    setBuilderMsg('')
    setError('')
    if (holdings.length >= MAX_HOLDINGS) {
      setBuilderMsg(`Maximum ${MAX_HOLDINGS} holdings allowed.`)
      return
    }
    if (!sec.is_active) {
      setBuilderMsg(`${sec.nse_symbol || sec.bse_symbol || sec.legal_name} is inactive/historical and cannot be added to an active portfolio.`)
      return
    }
    const sym = sec.nse_symbol || sec.bse_symbol || sec.bse_scrip_code || ''
    if (!sym) {
      setBuilderMsg('Selected security has no usable exchange symbol.')
      return
    }
    if (holdings.some((h) => h.security_id === sec.security_id)) {
      setBuilderMsg(`${sym} is already in your portfolio.`)
      return
    }
    const availEx: Array<'NSE' | 'BSE'> = []
    if (sec.listings.some((l) => l.exchange === 'NSE') || sec.nse_symbol) availEx.push('NSE')
    if (sec.listings.some((l) => l.exchange === 'BSE') || sec.bse_symbol) availEx.push('BSE')
    const defaultEx: 'NSE' | 'BSE' = availEx.includes('NSE') ? 'NSE' : availEx[0] || 'NSE'

    const remaining = Math.max(0, 100 - cashPct - holdings.reduce((s, h) => s + h.weight_pct, 0))
    const suggested = remaining > 0 ? Math.min(remaining, Math.round((100 - cashPct) / (holdings.length + 1) * 100) / 100) : 0
    setHoldings((prev) => [
      ...prev,
      {
        security_id: sec.security_id,
        ticker: sym,
        legal_name: sec.legal_name,
        isin: sec.isin,
        exchange: defaultEx,
        available_exchanges: availEx.length ? availEx : [defaultEx],
        market_segment: sec.market_segment,
        weight_pct: Math.round(suggested * 100) / 100,
        sector: sec.sector || 'Unspecified',
        industry: sec.industry || 'Unspecified',
        in_research_corpus: sec.research_coverage.in_research_corpus,
      },
    ])
  }

  function removeHolding(securityId: string) {
    setHoldings((prev) => prev.filter((h) => h.security_id !== securityId))
    setBuilderMsg('')
  }

  function updateWeight(securityId: string, raw: string) {
    const val = raw === '' ? 0 : Number(raw)
    setHoldings((prev) =>
      prev.map((h) => (h.security_id === securityId ? { ...h, weight_pct: Number.isFinite(val) ? val : 0 } : h)),
    )
  }

  function updateExchange(securityId: string, exch: 'NSE' | 'BSE') {
    setHoldings((prev) =>
      prev.map((h) => (h.security_id === securityId ? { ...h, exchange: exch } : h)),
    )
  }

  function applyEqualWeights() {
    if (holdings.length === 0) return
    const targetEquity = Math.max(0, 100 - cashPct)
    const per = Math.floor((targetEquity / holdings.length) * 100) / 100
    let used = 0
    setHoldings((prev) =>
      prev.map((h, i) => {
        if (i === prev.length - 1) {
          return { ...h, weight_pct: Math.round((targetEquity - used) * 100) / 100 }
        }
        used += per
        return { ...h, weight_pct: per }
      }),
    )
    setBuilderMsg('Applied equal weights across equity holdings.')
  }

  function loadSampleTemplate() {
    setHoldings(SAMPLE_TEMPLATE)
    setCashPct(10)
    setBuilderMsg('Loaded example template (not a personal or recommended portfolio). Modify or clear anytime.')
  }

  function clearDraft() {
    setHoldings([])
    setCashPct(0)
    setPortRes(null)
    setStressRes(null)
    setBtRes(null)
    setRebalRes([])
    setLastAnalyzed(null)
    setBuilderMsg('')
    setError('')
  }

  async function runAsset() {
    setLoading(true)
    setError('')
    try {
      const symbolArg = assetExchange === 'BSE' && !assetTicker.endsWith('.BO') ? `${assetTicker}.BO` : assetTicker
      setAssetRes(await analyzeAssetRisk({ ticker: symbolArg, period, benchmark_ticker: '^NSEI' }))
      setTab('asset')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Asset risk failed.')
    } finally {
      setLoading(false)
    }
  }

  async function runPortfolioAll() {
    if (!validation.valid) {
      setError(validation.errors[0] || 'Fix portfolio allocation errors before running analysis.')
      return
    }
    setLoading(true)
    setError('')
    const payloadHoldings: PortfolioHoldingInput[] = holdings.map((h) => ({
      ticker: h.ticker,
      weight: Number((h.weight_pct / 100).toFixed(6)),
      sector: h.sector,
      industry: h.industry,
      exchange: h.exchange,
    }))
    const cashW = Number((cashPct / 100).toFixed(6))
    try {
      const [p, s, b, rb] = await Promise.all([
        analyzePortfolioRisk({ holdings: payloadHoldings, cash_weight: cashW, period, cov_estimator: 'ledoit_wolf' }),
        stressTestPortfolio({ holdings: payloadHoldings, cash_weight: cashW, period, reverse_stress_target_loss: 0.2 }),
        validatePortfolioVaR({ holdings: payloadHoldings, cash_weight: cashW, period, confidence_level: 0.95, method: 'historical' }),
        comparePortfolioRebalancing({
          holdings: payloadHoldings,
          cash_weight: cashW,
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
      setLastAnalyzed({ holdings: payloadHoldings, cash_weight: cashW, period })
      setTab('portfolio')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Portfolio risk failed.')
    } finally {
      setLoading(false)
    }
  }

  const pct = (v: number | null | undefined, d = 2) => (v !== null && v !== undefined ? `${(v * 100).toFixed(d)}%` : '—')

  return (
    <section id="risk-intelligence" className="panel card" aria-labelledby="ri4-heading" style={{ marginTop: 14 }}>
      <div className="panel-head">
        <div>
          <p className="eyebrow">PHASE 4 · STATISTICAL RISK &amp; DYNAMIC PORTFOLIO BUILDER · ₹0 LOCAL CPU</p>
          <h2 id="ri4-heading">Statistical Risk &amp; Portfolio Intelligence</h2>
          <p className="muted small" style={{ margin: '4px 0 0' }}>
            Search the full Indian NSE/BSE security master to run individual asset risk or construct a custom 2–30 holding portfolio.
            <strong> Never</strong> guaranteed maximum losses. Draft holdings are saved on this device only.
          </p>
        </div>
      </div>

      {/* Mode Tabs */}
      <div role="tablist" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 16 }}>
        {(
          [
            ['portfolio', 'Portfolio Builder & Overview'],
            ['asset', 'Individual Asset Risk'],
            ['attribution', 'Risk Attribution'],
            ['stress', 'Stress Testing'],
            ['validation', 'Model Validation'],
          ] as [RiskTab, string][]
        ).map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={tab === k}
            className={tab === k ? 'btn btn-primary' : 'btn btn-ghost'}
            onClick={() => setTab(k)}
          >
            {lbl}
          </button>
        ))}
      </div>

      {/* Individual Asset Selector Bar */}
      {tab === 'asset' ? (
        <div className="card" style={{ background: 'var(--elevated)', marginBottom: 14 }}>
          <div className="asset-risk-bar">
            <SecuritySelector
              id="asset-risk-search"
              label="Search Asset (Name, NSE/BSE Symbol, or ISIN)"
              selectedSymbol={selectedAsset ? `${assetTicker} — ${selectedAsset.legal_name}` : assetTicker}
              includeHistorical={false}
              onSelect={(sec) => {
                const sym = sec.nse_symbol || sec.bse_symbol || ''
                setSelectedAsset(sec)
                setAssetTicker(sym)
                setAssetExchange(sec.nse_symbol ? 'NSE' : 'BSE')
              }}
            />
            <label className="small">
              <span className="tiny muted" style={{ display: 'block', marginBottom: 4, fontWeight: 600 }}>Window</span>
              <select value={period} onChange={(e) => setPeriod(e.target.value as '1y' | '2y' | '5y')}>
                <option value="1y">1 year</option>
                <option value="2y">2 years</option>
                <option value="5y">5 years</option>
              </select>
            </label>
            <button type="button" className="btn btn-primary" onClick={() => void runAsset()} disabled={loading || !assetTicker}>
              Analyze Asset Risk
            </button>
          </div>
          {selectedAsset ? (
            <div className="tiny muted" style={{ marginTop: 8, display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              <strong className="mono">{assetTicker}</strong>
              <span>{selectedAsset.legal_name}</span>
              <span>ISIN: <code className="mono">{selectedAsset.isin || 'N/A'}</code></span>
              <span className="pill-subtle">{selectedAsset.exchange}</span>
              {selectedAsset.is_sme ? <span className="tag">SME</span> : null}
              <span>{selectedAsset.listing_status.toUpperCase()}</span>
            </div>
          ) : null}
        </div>
      ) : (
        /* Dynamic Portfolio Builder Panel */
        <div className="portfolio-builder-grid">
          <div className="card" style={{ background: 'var(--elevated)', marginBottom: 0 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 15 }}>Build Custom Portfolio</h3>
                <span className="tiny muted">Add 2–30 active ordinary equities · Saved on this device only</span>
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                <button type="button" className="btn btn-ghost" style={{ padding: '5px 10px', fontSize: 12 }} onClick={applyEqualWeights} disabled={holdings.length === 0}>
                  <Scale size={13} /> Equal Weight
                </button>
                <button type="button" className="btn btn-ghost" style={{ padding: '5px 10px', fontSize: 12 }} onClick={loadSampleTemplate}>
                  <Plus size={13} /> Load Example Template
                </button>
                {holdings.length > 0 ? (
                  <button type="button" className="btn btn-ghost" style={{ padding: '5px 10px', fontSize: 12 }} onClick={clearDraft}>
                    Clear
                  </button>
                ) : null}
              </div>
            </div>

            <div style={{ marginBottom: 12 }}>
              <SecuritySelector
                id="portfolio-add-security"
                label="Add Company to Portfolio"
                placeholder="Search ICICI Bank, SBI, Bharti Airtel, ITC, ISIN…"
                clearOnSelect
                onSelect={addHolding}
              />
            </div>

            {builderMsg ? (
              <div className="tiny" style={{ color: 'var(--accent)', marginBottom: 8 }}>{builderMsg}</div>
            ) : null}

            {holdings.length === 0 ? (
              <div
                style={{
                  border: '1px dashed var(--border-strong)',
                  borderRadius: 8,
                  padding: '20px 14px',
                  textAlign: 'center',
                }}
              >
                <p className="small" style={{ margin: 0, fontWeight: 600 }}>Your portfolio draft is empty.</p>
                <p className="tiny muted" style={{ margin: '4px 0 0' }}>
                  Search above to add companies from the Indian security master, or click <em>Load Example Template</em> to test with an explicitly labelled sample.
                </p>
              </div>
            ) : (
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Company</th>
                      <th>Exchange</th>
                      <th>ISIN</th>
                      <th className="r" style={{ width: 110 }}>Weight (%)</th>
                      <th style={{ width: 42 }} aria-label="Remove" />
                    </tr>
                  </thead>
                  <tbody>
                    {holdings.map((h) => (
                      <tr key={h.security_id}>
                        <td>
                          <div style={{ fontWeight: 600, display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                            <span className="mono">{h.ticker}</span>
                            {h.market_segment === 'SME' ? <span className="tag">SME</span> : null}
                            {h.in_research_corpus ? <span className="pill-subtle">Filings</span> : null}
                          </div>
                          <div className="tiny muted">{h.legal_name}</div>
                        </td>
                        <td>
                          {h.available_exchanges.length > 1 ? (
                            <select
                              aria-label={`Exchange for ${h.ticker}`}
                              value={h.exchange}
                              onChange={(e) => updateExchange(h.security_id, e.target.value as 'NSE' | 'BSE')}
                            >
                              {h.available_exchanges.map((ex) => (
                                <option key={ex} value={ex}>{ex}</option>
                              ))}
                            </select>
                          ) : (
                            <span className="pill-subtle">{h.exchange}</span>
                          )}
                        </td>
                        <td className="tiny mono muted">{h.isin || 'N/A'}</td>
                        <td className="r">
                          <input
                            type="number"
                            min="0"
                            max="100"
                            step="0.5"
                            aria-label={`Weight percentage for ${h.ticker}`}
                            value={h.weight_pct}
                            onChange={(e) => updateWeight(h.security_id, e.target.value)}
                            style={{ width: 82, textAlign: 'right' }}
                          />
                        </td>
                        <td className="r">
                          <button
                            type="button"
                            className="btn btn-ghost"
                            aria-label={`Remove ${h.ticker}`}
                            style={{ padding: 6 }}
                            onClick={() => removeHolding(h.security_id)}
                          >
                            <Trash2 size={14} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* Risk Settings & Primary CTA */}
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'end', marginTop: 14, paddingTop: 12, borderTop: '1px solid var(--border)' }}>
              <label className="small">
                <span className="tiny muted" style={{ display: 'block', marginBottom: 4, fontWeight: 600 }}>Cash (%)</span>
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="1"
                  aria-label="Cash allocation percentage"
                  value={cashPct}
                  onChange={(e) => setCashPct(Number(e.target.value) || 0)}
                  style={{ width: 78 }}
                />
              </label>
              <label className="small">
                <span className="tiny muted" style={{ display: 'block', marginBottom: 4, fontWeight: 600 }}>Window</span>
                <select value={period} onChange={(e) => setPeriod(e.target.value as '1y' | '2y' | '5y')}>
                  <option value="1y">1 year</option>
                  <option value="2y">2 years</option>
                  <option value="5y">5 years</option>
                </select>
              </label>
              <label className="small">
                <span className="tiny muted" style={{ display: 'block', marginBottom: 4, fontWeight: 600 }}>Txn Cost (bps)</span>
                <input
                  type="number"
                  min="0"
                  max="200"
                  value={costBps}
                  onChange={(e) => setCostBps(Number(e.target.value) || 0)}
                  style={{ width: 76 }}
                />
              </label>
              <label className="small">
                <span className="tiny muted" style={{ display: 'block', marginBottom: 4, fontWeight: 600 }}>Cash Ret (%)</span>
                <input
                  type="number"
                  min="0"
                  max="15"
                  step="0.5"
                  value={cashRetPct}
                  onChange={(e) => setCashRetPct(Number(e.target.value) || 0)}
                  style={{ width: 76 }}
                />
              </label>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void runPortfolioAll()}
                disabled={loading || !validation.valid}
              >
                {loading ? 'Analyzing…' : `Analyze Selected Portfolio (${holdings.length})`}
              </button>
            </div>
          </div>

          {/* Allocation Donut & Reconciliation Card */}
          <div className="card" style={{ background: 'var(--elevated)', marginBottom: 0, display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h3 style={{ margin: 0, fontSize: 15 }}>Allocation</h3>
              <span
                className="tag"
                style={{
                  color: validation.valid ? 'var(--positive)' : 'var(--warning)',
                  borderColor: validation.valid ? 'var(--positive)' : 'var(--warning-border)',
                }}
              >
                {validation.totalPct.toFixed(1)}% / 100%
              </span>
            </div>

            {pieData.length > 0 ? (
              <div style={{ width: '100%', height: 190 }}>
                <ResponsiveContainer>
                  <PieChart>
                    <Pie data={pieData} dataKey="value" nameKey="name" innerRadius={50} outerRadius={78} paddingAngle={2}>
                      {pieData.map((entry, idx) => (
                        <Cell
                          key={entry.name}
                          fill={
                            entry.name === 'Unallocated'
                              ? colors.border
                              : entry.name === 'Cash'
                                ? colors.muted
                                : PIE_COLORS[idx % PIE_COLORS.length]
                          }
                        />
                      ))}
                    </Pie>
                    <Tooltip
                      contentStyle={{
                        background: colors.surface,
                        border: `1px solid ${colors.border}`,
                        borderRadius: 8,
                        color: colors.text,
                        fontSize: 12,
                      }}
                      formatter={(val: unknown) => `${Number(val).toFixed(2)}%`}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div style={{ height: 160, display: 'grid', placeItems: 'center' }} className="tiny muted">
                No holdings allocated yet
              </div>
            )}

            <div className="small" style={{ display: 'grid', gap: 4 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span className="muted">Equity Allocated</span>
                <strong className="num">{validation.equityTotal.toFixed(2)}%</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span className="muted">Cash Allocation</span>
                <strong className="num">{cashPct.toFixed(2)}%</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span className="muted">Remaining Unallocated</span>
                <strong className="num" style={{ color: Math.abs(validation.unallocatedPct) <= 0.05 ? 'var(--positive)' : 'var(--warning)' }}>
                  {validation.unallocatedPct.toFixed(2)}%
                </strong>
              </div>
            </div>

            {validation.errors.length > 0 ? (
              <div style={{ background: 'var(--warning-bg)', border: '1px solid var(--warning-border)', borderRadius: 6, padding: '8px 10px' }}>
                {validation.errors.map((e, i) => (
                  <div key={i} className="tiny" style={{ color: 'var(--warning)' }}>• {e}</div>
                ))}
              </div>
            ) : (
              <div className="tiny" style={{ color: 'var(--positive)' }}>
                Allocation reconciled cleanly. Ready to analyze.
              </div>
            )}
          </div>
        </div>
      )}

      {error ? <div className="error-box" role="alert" style={{ marginBottom: 12 }}>{error}</div> : null}
      {loading ? <div className="loading">Computing statistical risk &amp; backtests…</div> : null}

      {/* Analyzed Portfolio Provenance Strip */}
      {lastAnalyzed && tab !== 'asset' ? (
        <div className="tiny muted" style={{ marginBottom: 10, padding: '8px 12px', border: '1px solid var(--border)', borderRadius: 6, background: 'var(--elevated)' }}>
          <strong>Analyzed Holdings ({lastAnalyzed.period}):</strong>{' '}
          {lastAnalyzed.holdings.map((h) => `${h.ticker} (${(h.weight * 100).toFixed(1)}% · ${h.exchange || 'NSE'})`).join(' · ')}
          {' '}· Cash {(lastAnalyzed.cash_weight * 100).toFixed(1)}%
          {portRes ? ` · Provider: ${portRes.provenance.provider} · ${portRes.provenance.start_date} → ${portRes.provenance.end_date} (n=${portRes.provenance.observations})` : ''}
        </div>
      ) : null}

      {/* Tab A: Individual Asset */}
      {tab === 'asset' && assetRes ? (
        <div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10, marginBottom: 12 }}>
            <div className="card" style={{ marginBottom: 0, padding: 12 }}>
              <div className="tiny muted">ANN. VOLATILITY</div>
              <strong style={{ fontSize: '1.2rem' }}>{pct(assetRes.volatility.annualized_volatility)}</strong>
              <div className="tiny muted">EWMA: {pct(assetRes.volatility.ewma_annualized)}</div>
            </div>
            <div className="card" style={{ marginBottom: 0, padding: 12 }}>
              <div className="tiny muted">MAX DRAWDOWN</div>
              <strong style={{ fontSize: '1.2rem' }}>{pct(assetRes.downside.max_drawdown)}</strong>
              <div className="tiny muted">Max dur: {assetRes.downside.max_drawdown_duration_sessions}d</div>
            </div>
            <div className="card" style={{ marginBottom: 0, padding: 12 }}>
              <div className="tiny muted">BETA VS ^NSEI</div>
              <strong style={{ fontSize: '1.2rem' }}>{assetRes.risk_adjusted.beta?.toFixed(2) ?? '—'}</strong>
              <div className="tiny muted">Skew: {assetRes.distribution.skewness ?? '—'}</div>
            </div>
            <div className="card" style={{ marginBottom: 0, padding: 12 }}>
              <div className="tiny muted">EXCESS KURTOSIS</div>
              <strong style={{ fontSize: '1.2rem' }}>{assetRes.distribution.excess_kurtosis ?? '—'}</strong>
              <div className="tiny muted">n={assetRes.provenance.observations} obs</div>
            </div>
          </div>
          <div className="table-scroll">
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
          </div>
          <p className="tiny muted" style={{ marginTop: 8 }}>
            Source: {assetRes.provenance.provider} ({assetRes.provenance.start_date} → {assetRes.provenance.end_date}) ·
            Calendar: <code>{assetRes.provenance.calendar_version}</code> ·
            {assetRes.warnings.join(' ')}
          </p>
        </div>
      ) : null}

      {/* Tab B: Portfolio Overview */}
      {tab === 'portfolio' && portRes ? (
        <div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10, marginBottom: 12 }}>
            <div className="card" style={{ marginBottom: 0, padding: 12 }}>
              <div className="tiny muted">PORTFOLIO VOL (ANN.)</div>
              <strong style={{ fontSize: '1.2rem' }}>{pct(portRes.portfolio_volatility_annualized)}</strong>
            </div>
            <div className="card" style={{ marginBottom: 0, padding: 12 }}>
              <div className="tiny muted">MAX DRAWDOWN</div>
              <strong style={{ fontSize: '1.2rem' }}>{pct(portRes.downside.max_drawdown)}</strong>
            </div>
            <div className="card" style={{ marginBottom: 0, padding: 12 }}>
              <div className="tiny muted">HHI / EFFECTIVE N</div>
              <strong style={{ fontSize: '1.2rem' }}>
                {portRes.concentration.hhi_equity.toFixed(3)} / {portRes.concentration.effective_num_positions.toFixed(2)}
              </strong>
            </div>
            <div className="card" style={{ marginBottom: 0, padding: 12 }}>
              <div className="tiny muted">CASH / RECONCILED</div>
              <strong style={{ fontSize: '1.2rem' }}>
                {pct(portRes.cash_weight, 1)} / {portRes.reconciled ? 'YES' : 'NO'}
              </strong>
            </div>
          </div>
          <p className="tiny muted">
            {portRes.concentration.note} Complete-case sessions: {portRes.covariance.complete_case_observations}.
            {portRes.warnings.length > 0 ? ` · Warnings: ${portRes.warnings.join(' ')}` : ''}
          </p>
          {rebalRes.length > 0 ? (
            <div className="table-scroll" style={{ marginTop: 10 }}>
              <table className="data-table">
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
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Tab C: Attribution */}
      {tab === 'attribution' && portRes ? (
        <div className="table-scroll">
          <p className="tiny muted">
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
                  <td>{pct(c.weight, 2)}</td>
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
          <pre style={{ whiteSpace: 'pre-wrap', background: 'var(--elevated)', border: '1px solid var(--border)', padding: 12, borderRadius: 6, overflowX: 'auto' }}>
            {JSON.stringify(stressRes, null, 2)}
          </pre>
        </div>
      ) : null}

      {/* Tab E: Model Validation */}
      {tab === 'validation' && btRes ? (
        <div className="small" style={{ display: 'grid', gap: 6 }}>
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
          {btRes.low_power_warning ? <p style={{ color: 'var(--warning)' }}>{btRes.low_power_warning}</p> : null}
        </div>
      ) : null}
    </section>
  )
}
