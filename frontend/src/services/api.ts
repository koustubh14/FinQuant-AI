import type { Analysis, RAGResponse, RAGStatus, RetrievalStrategy } from '../types'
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
