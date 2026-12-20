import { describe, expect, it, vi } from 'vitest'
import { askRag } from './services/api'

describe('RAG API client', () => {
  it('posts ticker, question, and strategy to /api/rag/ask', async () => {
    const payload = {
      status: 'answered',
      answer_mode: 'siliconflow_llm',
      confidence: 'high',
      abstained: false,
      conflicting_disclosures: [],
      ticker: 'AAPL',
      answer: 'Apple manufactures outside the US [AAPL-2026-SUPPLY].',
      extracted_passages: [],
      citations: [],
      evidence: [],
      source_documents: [],
      retrieval: {
        strategy: 'rrf_reranked',
        backend: 'local-lexical-index',
        dense_backend: 'unavailable',
        reranker_mode: 'lexical-reranker',
        candidates_considered: 20,
        top_k_requested: 5,
        chunks_retrieved: 1,
        filters_applied: { ticker: 'AAPL' },
        index_version: 'AAPL-2026-test',
        min_score_threshold: 0.08,
        llm_used: true,
        llm_model: 'Qwen/Qwen3-8B',
      },
      latency: { retrieval_ms: 1.1, rerank_ms: 0.4, generation_ms: 120.5, extraction_ms: 0, total_ms: 122.0 },
      token_usage: { prompt_tokens: 400, completion_tokens: 60, total_tokens: 460 },
      warnings: [],
    }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    const result = await askRag('AAPL', 'What are risks?', 5, 'rrf_reranked')
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    expect(result.answer_mode).toBe('siliconflow_llm')
    expect(result.retrieval.llm_model).toBe('Qwen/Qwen3-8B')
    expect(result.token_usage?.total_tokens).toBe(460)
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
