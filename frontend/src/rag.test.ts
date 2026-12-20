import { describe, expect, it, vi } from 'vitest'
import { askRag } from './services/api'

describe('RAG API client', () => {
  it('posts ticker, question, and strategy to /api/rag/ask', async () => {
    const payload = {
      status: 'answered',
      answer_mode: 'extractive',
      ticker: 'AAPL',
      answer: 'Evidence-extracted passages from official SEC filings.',
      extracted_passages: ['Sample excerpt.'],
      citations: [],
      evidence: [],
      source_documents: [],
      retrieval: {
        strategy: 'hybrid',
        backend: 'local-lexical-index',
        top_k_requested: 5,
        chunks_retrieved: 1,
        filters_applied: { ticker: 'AAPL' },
        index_version: 'AAPL-2026-test',
        min_score_threshold: 0.08,
        llm_used: false,
      },
      latency: { retrieval_ms: 1.1, extraction_ms: 0.3, total_ms: 1.4 },
      warnings: [],
    }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    const result = await askRag('AAPL', 'What are risks?', 5, 'hybrid')
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    expect(result.answer_mode).toBe('extractive')
    expect(result.retrieval.llm_used).toBe(false)
    expect(result.ticker).toBe('AAPL')
    fetchSpy.mockRestore()
  })

  it('surfaces backend validation error messages cleanly', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: [{ msg: 'Question too short' }] }), {
        status: 422,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    await expect(askRag('AAPL', 'hi', 5, 'bm25')).rejects.toThrow('Question too short')
    fetchSpy.mockRestore()
  })
})
