import { describe, expect, it, vi } from 'vitest'
import { askRag } from './services/api'

describe('RAG API client', () => {
  it('posts ticker and question to /api/rag/ask and returns structured response', async () => {
    const payload = {
      status: 'unconfigured',
      ticker: 'AAPL',
      answer: 'GEMINI_API_KEY is not configured.',
      model: null,
      citations: [],
      evidence: [],
      source_documents: [],
      retrieval: {
        backend: 'bundled-numpy-index',
        embedding_model: 'gemini-embedding-001',
        embedding_dimensions: null,
        top_k_requested: 5,
        chunks_retrieved: 0,
        filters_applied: { ticker: 'AAPL' },
        index_version: 'AAPL-2026-test',
        embeddings_ready: false,
        min_score_threshold: 0.25,
      },
      latency: { embedding_ms: 0, retrieval_ms: 0, generation_ms: 0, total_ms: 1.2 },
      warnings: [],
    }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    const result = await askRag('AAPL', 'What are risks?', 5)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    expect(result.status).toBe('unconfigured')
    expect(result.ticker).toBe('AAPL')
    fetchSpy.mockRestore()
  })

  it('surfaces backend error messages cleanly', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: [{ msg: 'Question too short' }] }), {
        status: 422,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    await expect(askRag('AAPL', 'hi', 5)).rejects.toThrow('Question too short')
    fetchSpy.mockRestore()
  })
})
