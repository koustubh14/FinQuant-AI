import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { askRag, getRagStatus } from '../services/api'
import type { RAGResponse, RAGStatus } from '../types'
import { safeUrl } from '../utils'

const EXAMPLE_QUESTIONS = [
  "What are Apple's major business risks?",
  'What does management say about competitive pressure?',
  'What are the major supply-chain dependencies?',
  'What strategic priorities are described in the filing?',
]

const STATUS_LABELS: Record<RAGResponse['status'], string> = {
  answered: 'Grounded answer',
  insufficient_evidence: 'Insufficient evidence',
  no_documents: 'No filing indexed',
  unconfigured: 'API key required',
  unavailable: 'Provider unavailable',
}

export function ResearchAssistant({ defaultTicker = 'AAPL' }: { defaultTicker?: string }) {
  const [ticker, setTicker] = useState(defaultTicker)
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
        if (active) setStatus(data)
      })
      .catch(() => {
        if (active) setStatus(null)
      })
    return () => {
      active = false
    }
  }, [])

  async function submitQuestion(q: string) {
    const trimmed = q.trim()
    if (trimmed.length < 3) return
    setLoading(true)
    setError('')
    try {
      const response = await askRag(ticker.trim().toUpperCase(), trimmed, 5)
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

  return (
    <section className="panel rag-panel" id="research-assistant">
      <div className="panel-head">
        <div>
          <p className="eyebrow">RAG / Official SEC EDGAR Filings</p>
          <h2>Ask Financial Research</h2>
        </div>
        <span className="tag">
          {status
            ? status.configured && status.embeddings_ready
              ? `${status.chunk_count} chunks ready`
              : status.embeddings_ready
                ? 'Key required'
                : `${status.chunk_count} chunks · unembedded`
            : 'Filing Q&A'}
        </span>
      </div>

      <p className="small muted">
        Evidence-grounded Q&amp;A over official annual filings. Answers never alter Python quantitative
        calculations or BUY/HOLD/SELL recommendations.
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
          {loading ? 'Searching…' : 'Ask'}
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
          Retrieving relevant filing passages and generating a citation-verified answer…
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
              {result.model ? ` · ${result.model}` : ''}
              {` · ${result.retrieval.chunks_retrieved} chunks · ${result.latency.total_ms.toFixed(0)} ms`}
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
                        <span className="mono small">sim {cite.score.toFixed(3)}</span>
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
              <summary>Inspect retrieved evidence ({result.evidence.length} passages)</summary>
              <div className="rag-evidence-list">
                {result.evidence.map((ev) => (
                  <div key={ev.chunk_id} className="rag-evidence-item">
                    <div className="rag-citation-head">
                      <b>
                        {ev.section} · FY{ev.fiscal_year}
                        {ev.page != null ? ` · p.${ev.page}` : ''}
                      </b>
                      <span className="mono small">{ev.score.toFixed(3)}</span>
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
