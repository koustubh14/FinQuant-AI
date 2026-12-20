import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { askRag, getRagStatus } from '../services/api'
import type { RAGResponse, RAGStatus, RetrievalStrategy } from '../types'
import { safeUrl } from '../utils'

const EXAMPLE_QUESTIONS = [
  "What are Apple's major business risks?",
  'What does management say about competitive pressure?',
  'What are the major supply-chain dependencies?',
  'What were iPhone net sales in FY2026?',
]

const STATUS_LABELS: Record<RAGResponse['status'], string> = {
  answered: 'Evidence extracted',
  insufficient_evidence: 'Insufficient evidence',
  no_documents: 'No filing indexed',
  blocked: 'Blocked by safety guard',
}

const STRATEGY_LABELS: Record<RetrievalStrategy, string> = {
  hybrid: 'Hybrid (BM25 + TF-IDF)',
  bm25: 'Okapi BM25',
  tfidf: 'TF-IDF Cosine',
}

export function ResearchAssistant({ defaultTicker = 'AAPL' }: { defaultTicker?: string }) {
  const [ticker, setTicker] = useState(defaultTicker)
  const [strategy, setStrategy] = useState<RetrievalStrategy>('hybrid')
  const [question, setQuestion] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<RAGResponse | null>(null)
  const [status, setStatus] = useState<RAGStatus | null>(null)

  useEffect(() => {
    setTicker(defaultTicker.toUpperCase())
  }, [defaultTicker])

  useEffect(() => {
    let active = true
    getRagStatus()
      .then((data) => {
        if (active) {
          setStatus(data)
          setStrategy(data.default_strategy)
        }
      })
      .catch(() => {
        if (active) setStatus(null)
      })
    return () => {
      active = false
    }
  }, [])

  async function submitQuestion(q: string, overrideStrategy?: RetrievalStrategy) {
    const trimmed = q.trim()
    if (trimmed.length < 3) return
    setLoading(true)
    setError('')
    try {
      const response = await askRag(
        ticker.trim().toUpperCase(),
        trimmed,
        5,
        overrideStrategy ?? strategy,
      )
      setResult(response)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to query financial research assistant.')
    } finally {
      setLoading(false)
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    void submitQuestion(question)
  }

  const tickers = status?.available_tickers?.length ? status.available_tickers : ['AAPL']
  const strategies = status?.available_strategies?.length
    ? status.available_strategies
    : (['hybrid', 'bm25', 'tfidf'] as RetrievalStrategy[])

  return (
    <section className="panel rag-panel" id="research-assistant">
      <div className="panel-head">
        <div>
          <p className="eyebrow">Retrieval / Official SEC EDGAR Filings · Zero-Cost</p>
          <h2>Ask Financial Research</h2>
        </div>
        <span className="tag">
          {status?.ready ? `${status.chunk_count} chunks · Extractive (no LLM)` : 'Extractive · No LLM'}
        </span>
      </div>

      <p className="small muted">
        Deterministic <strong>BM25 / TF-IDF lexical retrieval</strong> over official annual filings.
        Responses are <strong>evidence-extracted verbatim</strong> with verified citations — no LLM
        generation, no API keys, and zero impact on Python quantitative calculations or
        BUY/HOLD/SELL recommendations.
      </p>

      <form className="rag-form" onSubmit={handleSubmit}>
        <label className="rag-ticker">
          Ticker
          <select value={ticker} onChange={(e) => setTicker(e.target.value)} aria-label="Filing ticker">
            {tickers.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
            {!tickers.includes(ticker) ? <option value={ticker}>{ticker}</option> : null}
          </select>
        </label>
        <label className="rag-ticker">
          Strategy
          <select
            value={strategy}
            onChange={(e) => setStrategy(e.target.value as RetrievalStrategy)}
            aria-label="Retrieval strategy"
          >
            {strategies.map((s) => (
              <option key={s} value={s}>
                {STRATEGY_LABELS[s]}
              </option>
            ))}
          </select>
        </label>
        <label className="rag-question">
          Question
          <input
            required
            minLength={3}
            maxLength={1000}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about risks, supply chain, segment revenue, or R&D..."
          />
        </label>
        <button className="primary-button" type="submit" disabled={loading || question.trim().length < 3}>
          {loading ? 'Searching…' : 'Search'}
        </button>
      </form>

      <div className="rag-examples" aria-label="Example research questions">
        {EXAMPLE_QUESTIONS.map((example) => (
          <button
            key={example}
            type="button"
            className="rag-chip"
            disabled={loading}
            onClick={() => {
              setQuestion(example)
              void submitQuestion(example)
            }}
          >
            {example}
          </button>
        ))}
      </div>

      {error ? (
        <div className="error" role="alert">
          <b>Research query failed.</b> {error}
        </div>
      ) : null}

      {loading ? (
        <div className="loading" role="status">
          Scoring filing chunks and extracting cited evidence passages…
        </div>
      ) : null}

      {result ? (
        <div className="rag-result" aria-live="polite">
          <div className="rag-meta-bar">
            <span className={`rag-status rag-status-${result.status}`}>
              {STATUS_LABELS[result.status]}
            </span>
            <span className="small muted">
              {result.ticker}
              {` · ${STRATEGY_LABELS[result.retrieval.strategy]}`}
              {` · ${result.retrieval.chunks_retrieved} passages · ${result.latency.total_ms.toFixed(1)} ms`}
            </span>
          </div>

          <p className="narrative rag-answer">{result.answer}</p>

          {result.warnings.length > 0 ? (
            <ul className="small muted rag-warnings">
              {result.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          ) : null}

          {result.citations.length > 0 ? (
            <div className="rag-citations">
              <p className="eyebrow">Verified Source Citations</p>
              <div className="rag-citation-list">
                {result.citations.map((cite) => {
                  const href = safeUrl(cite.source_url)
                  return (
                    <article key={cite.chunk_id} className="rag-citation-card">
                      <div className="rag-citation-head">
                        <strong>
                          {cite.document_title} · FY{cite.fiscal_year}
                        </strong>
                        <span className="mono small">score {cite.score.toFixed(3)}</span>
                      </div>
                      <p className="small muted">
                        {cite.section}
                        {cite.page != null ? ` · Page ${cite.page}` : ' · Page unavailable'}
                        {` · Filed ${cite.filing_date}`}
                      </p>
                      <div className="rag-citation-foot">
                        <span className="mono small">{cite.chunk_id}</span>
                        {href ? (
                          <a href={href} target="_blank" rel="noreferrer" className="text-button">
                            Official filing ↗
                          </a>
                        ) : null}
                      </div>
                    </article>
                  )
                })}
              </div>
            </div>
          ) : null}

          {result.evidence.length > 0 ? (
            <details>
              <summary>Inspect retrieved passages ({result.evidence.length} chunks)</summary>
              <div className="rag-evidence-list">
                {result.evidence.map((ev) => (
                  <div key={ev.chunk_id} className="rag-evidence-item">
                    <div className="rag-citation-head">
                      <b>
                        {ev.section} · FY{ev.fiscal_year}
                        {ev.page != null ? ` · p.${ev.page}` : ''}
                      </b>
                      <span className="mono small">score {ev.score.toFixed(3)}</span>
                    </div>
                    <p className="small">{ev.excerpt}</p>
                    <small className="mono muted">{ev.chunk_id}</small>
                  </div>
                ))}
              </div>
            </details>
          ) : null}
        </div>
      ) : null}
    </section>
  )
}
