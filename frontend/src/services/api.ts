import type {
  Analysis,
  AssetRiskResponse,
  ClaimVerifyResponse,
  CompanyOverviewResponse,
  DashboardSummaryResponse,
  FactReviewAction,
  FactReviewQueueResponse,
  FactReviewRecord,
  FinancialCoverageResponse,
  FinancialFact,
  FinancialMetricsResponse,
  FinancialStatementResponse,
  FinancialStatementType,
  ForecastTargetType,
  ForecastValidationMode,
  ForecastValidationResponse,
  IndiaCompany,
  IndiaCorpusStatus,
  IndiaDocument,
  IndiaSearchResponse,
  PortfolioHoldingInput,
  PortfolioRiskResponse,
  PersistedReportSummary,
  RAGResponse,
  RAGStatus,
  RebalanceComparisonItem,
  RetrievalStrategy,
  RuntimeCapabilities,
  SecurityListResponse,
  SecuritySearchResponse,
  SecurityStatsResponse,
  SecuritySummary,
  UnifiedResearchReport,
  VaRBacktestResult,
} from '../types'
async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {...init, signal: AbortSignal.timeout(180_000)})
  const body = await response.json()
  if (!response.ok) {
    const detail = Array.isArray(body.detail) ? body.detail.map((d: {msg: string}) => d.msg).join('; ') : body.detail
    throw new Error(body.error?.message || detail || `Request failed (${response.status})`)
  }
  return body as T
}
export const analyze = (symbol: string, period: string, forecast_horizon: number, include_ai: boolean, annual_risk_free: number) =>
  requestJson<Analysis>('/api/analyze', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({symbol, period, forecast_horizon, include_ai, annual_risk_free})})
export const loadAnalysis = (id: string) => requestJson<Analysis>(`/api/analysis/${encodeURIComponent(id)}`)
export const getRagStatus = () => requestJson<RAGStatus>('/api/rag/status')
export const askRag = (
  ticker: string,
  question: string,
  top_k = 5,
  strategy: RetrievalStrategy = 'hybrid',
  fiscal_year?: number,
) =>
  requestJson<RAGResponse>('/api/rag/ask', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ticker, question, top_k, strategy, ...(fiscal_year ? {fiscal_year} : {})}),
  })
export const getIndiaCompanies = () =>
  requestJson<{count: number; companies: IndiaCompany[]}>('/api/research/companies')
export const getIndiaDocuments = (ticker?: string) =>
  requestJson<{total: number; documents: IndiaDocument[]}>(
    `/api/research/documents${ticker ? `?ticker=${encodeURIComponent(ticker)}` : ''}`,
  )
export const getIndiaCorpusStatus = () => requestJson<IndiaCorpusStatus>('/api/research/status')
export const searchIndiaFilings = (payload: {
  query: string
  ticker?: string
  financial_years?: string[]
  document_types?: string[]
  reporting_basis?: 'consolidated' | 'standalone' | 'all'
  strategy?: RetrievalStrategy
  top_k?: number
}) =>
  requestJson<IndiaSearchResponse>('/api/research/search', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  })

// --- Phase 2: Financial Intelligence & Claim Verification ---
export const getFinancialCoverage = (ticker: string) =>
  requestJson<FinancialCoverageResponse>(`/api/financial/coverage/${encodeURIComponent(ticker)}`)

export const getFinancialFacts = (ticker: string, basis = 'all') =>
  requestJson<{ticker: string; total: number; facts: FinancialFact[]}>(
    `/api/financial/facts/${encodeURIComponent(ticker)}?basis=${encodeURIComponent(basis)}&limit=200`,
  )

export const getFinancialStatement = (
  ticker: string,
  statementType: FinancialStatementType,
  basis: 'consolidated' | 'standalone' = 'consolidated',
  includeQuarters = false,
) =>
  requestJson<FinancialStatementResponse>(
    `/api/financial/statements/${encodeURIComponent(ticker)}?statement_type=${statementType}&basis=${basis}&include_quarters=${includeQuarters}`,
  )

export const getFinancialMetrics = (
  ticker: string,
  financialYear = 'FY2025-26',
  comparisonYear = 'FY2024-25',
  basis: 'consolidated' | 'standalone' = 'consolidated',
) =>
  requestJson<FinancialMetricsResponse>(
    `/api/financial/metrics/${encodeURIComponent(ticker)}?financial_year=${encodeURIComponent(financialYear)}&comparison_year=${encodeURIComponent(comparisonYear)}&basis=${basis}`,
  )

export const verifyFinancialClaim = (payload: {
  claim: string
  ticker?: string
  financial_year?: string
  comparison_year?: string
  basis?: 'consolidated' | 'standalone'
}) =>
  requestJson<ClaimVerifyResponse>('/api/claims/verify', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  })

export const getFactReviewQueue = (ticker?: string) =>
  requestJson<FactReviewQueueResponse>(
    `/api/financial/review/queue${ticker ? `?ticker=${encodeURIComponent(ticker)}&limit=100` : '?limit=100'}`,
  )

export const submitFactReview = (
  factId: string,
  payload: {
    action: FactReviewAction
    reviewer_id: string
    reason: string
    corrected_raw_value?: string
    corrected_metric?: string
    source_page_checked?: number
  },
) =>
  requestJson<FactReviewRecord>(`/api/financial/facts/${encodeURIComponent(factId)}/review`, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  })

// --- Phase 3: Forecast Integrity & Honest Statistical Validation ---
export const validateForecastIntegrity = (payload: {
  ticker: string
  target: ForecastTargetType
  horizon: 1 | 5 | 20 | 60
  validation_mode: ForecastValidationMode
  period: '1y' | '2y' | '5y'
}) =>
  requestJson<ForecastValidationResponse>('/api/forecast/validate', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  })

export const getLatestForecastEvaluation = (ticker: string) =>
  requestJson<ForecastValidationResponse>(`/api/forecast/evaluation/${encodeURIComponent(ticker)}`)

// --- Phase 4: Statistical Risk & Portfolio Intelligence ---
export const analyzeAssetRisk = (payload: {
  ticker: string
  period: '1y' | '2y' | '5y'
  benchmark_ticker?: string
}) =>
  requestJson<AssetRiskResponse>('/api/risk/asset/analyze', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  })

export const analyzePortfolioRisk = (payload: {
  holdings: PortfolioHoldingInput[]
  cash_weight: number
  period: '1y' | '2y' | '5y'
  cov_estimator: 'sample' | 'ledoit_wolf'
}) =>
  requestJson<PortfolioRiskResponse>('/api/risk/portfolio/analyze', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  })

export const stressTestPortfolio = (payload: {
  holdings: PortfolioHoldingInput[]
  cash_weight: number
  period: '1y' | '2y' | '5y'
  reverse_stress_target_loss: number
}) =>
  requestJson<Record<string, unknown>>('/api/risk/portfolio/stress', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  })

export const validatePortfolioVaR = (payload: {
  holdings: PortfolioHoldingInput[]
  cash_weight: number
  period: '1y' | '2y' | '5y'
  confidence_level: number
  method: 'historical' | 'gaussian' | 'student_t' | 'ewma'
}) =>
  requestJson<VaRBacktestResult>('/api/risk/portfolio/validate', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  })

export const comparePortfolioRebalancing = (payload: {
  holdings: PortfolioHoldingInput[]
  cash_weight: number
  period: '1y' | '2y' | '5y'
  annual_cash_return: number
  transaction_cost_bps: number
  slippage_bps: number
}) =>
  requestJson<{
    tickers: string[]
    observations: number
    window_start: string
    window_end: string
    comparisons: RebalanceComparisonItem[]
    warnings: string[]
  }>('/api/risk/portfolio/compare-rebalancing', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  })

// --- Phase 5 / 5.1: Unified Research Platform ---
export const getPlatformDashboardSummary = () =>
  requestJson<DashboardSummaryResponse>('/api/platform/dashboard/summary')

export const getPlatformRuntimeCapabilities = () =>
  requestJson<RuntimeCapabilities>('/api/platform/runtime-capabilities')

export const getPlatformCompanyOverview = (ticker: string) =>
  requestJson<CompanyOverviewResponse>(`/api/platform/companies/${encodeURIComponent(ticker)}/overview`)

export const listUnifiedReports = (ticker?: string) =>
  requestJson<{total: number; reports: PersistedReportSummary[]}>(
    `/api/platform/reports${ticker ? `?ticker=${encodeURIComponent(ticker)}` : ''}`,
  )

export const getUnifiedReport = (researchId: string) =>
  requestJson<UnifiedResearchReport>(`/api/platform/reports/${encodeURIComponent(researchId)}`)

export const generateUnifiedReport = (payload: {
  ticker: string
  financial_year: string
  comparison_year: string
  basis: 'consolidated' | 'standalone'
  claims_to_verify?: string[]
  forecast_run_ids?: string[]
  risk_analysis_ids?: string[]
}) =>
  requestJson<UnifiedResearchReport>('/api/platform/reports/generate', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  })

// --- Phase 1 Market Terminal APIs ---
import type {
  CommercialPlansResponse,
  HistoryRange,
  IndiaResearchAskResponse,
  MarketHistoryResponse,
  MarketMoversResponse,
  MarketOverviewResponse,
  MarketQuote,
  MarketSearchResult,
} from '../types'

export const getMarketsOverview = () =>
  requestJson<MarketOverviewResponse>('/api/markets/overview')

export const getMarketsQuotes = (symbols: string[]) =>
  requestJson<{ quotes: MarketQuote[]; partial_failures: Array<{ symbol: string; error: string }> }>(
    `/api/markets/quotes?symbols=${encodeURIComponent(symbols.join(','))}`,
  )

export const getMarketsHistory = (symbol: string, range: HistoryRange = '3M', exchange?: string) => {
  const params = new URLSearchParams({ range })
  if (exchange) params.set('exchange', exchange)
  return requestJson<MarketHistoryResponse>(
    `/api/markets/history/${encodeURIComponent(symbol)}?${params.toString()}`,
  )
}

export const searchMarkets = (q: string) =>
  requestJson<{ query: string; results: MarketSearchResult[]; scope_note: string }>(
    `/api/markets/search?q=${encodeURIComponent(q)}`,
  )

export const getMarketsMovers = () =>
  requestJson<MarketMoversResponse>('/api/markets/movers')

// --- Phase 2 India Research Synthesis ---
export const askIndiaResearch = (payload: {
  query: string
  ticker?: string
  financial_years?: string[]
  document_types?: string[]
  reporting_basis?: 'consolidated' | 'standalone' | 'all'
  top_k?: number
}) =>
  requestJson<IndiaResearchAskResponse>('/api/research/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

// --- Phase 3 Commercial Foundations ---
export const getCommercialPlans = () =>
  requestJson<CommercialPlansResponse>('/api/commercial/plans')

export const submitWaitlist = (payload: { email: string; name?: string; role?: string; consent: boolean }) =>
  requestJson<{ status: string; persistence: string; message: string }>('/api/commercial/waitlist', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

// --- Full Indian NSE + BSE Security Master ---
export const listSecurities = (params: {
  q?: string
  exchange?: string
  segment?: string
  instrument_type?: string
  listing_status?: string
  sector?: string
  include_sme?: boolean
  limit?: number
  cursor?: string | null
}) => {
  const sp = new URLSearchParams()
  if (params.q) sp.set('q', params.q)
  if (params.exchange) sp.set('exchange', params.exchange)
  if (params.segment) sp.set('segment', params.segment)
  if (params.instrument_type) sp.set('instrument_type', params.instrument_type)
  if (params.listing_status) sp.set('listing_status', params.listing_status)
  if (params.sector) sp.set('sector', params.sector)
  if (params.include_sme !== undefined) sp.set('include_sme', String(params.include_sme))
  if (params.limit !== undefined) sp.set('limit', String(params.limit))
  if (params.cursor) sp.set('cursor', params.cursor)
  return requestJson<SecurityListResponse>(`/api/securities?${sp.toString()}`)
}

export const searchSecurities = (
  q: string,
  options: { exchange?: string; segment?: string; include_sme?: boolean; include_historical?: boolean; limit?: number } = {},
) => {
  const sp = new URLSearchParams({ q })
  if (options.exchange) sp.set('exchange', options.exchange)
  if (options.segment) sp.set('segment', options.segment)
  if (options.include_sme !== undefined) sp.set('include_sme', String(options.include_sme))
  if (options.include_historical !== undefined) sp.set('include_historical', String(options.include_historical))
  if (options.limit !== undefined) sp.set('limit', String(options.limit))
  return requestJson<SecuritySearchResponse>(`/api/securities/search?${sp.toString()}`)
}

export const getSecurityById = (securityId: string) =>
  requestJson<SecuritySummary>(`/api/securities/${encodeURIComponent(securityId)}`)

export const getSecurityBySymbol = (symbol: string, exchange?: string) => {
  const sp = exchange ? `?exchange=${encodeURIComponent(exchange)}` : ''
  return requestJson<SecuritySummary>(`/api/securities/by-symbol/${encodeURIComponent(symbol)}${sp}`)
}

export const getSecurityStats = () =>
  requestJson<SecurityStatsResponse>('/api/securities/stats')
