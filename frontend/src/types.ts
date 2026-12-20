export interface Metrics { mae: number; rmse: number; mape: number | null; directional_accuracy: number }
export interface HistoryPoint {
  date: string; open: number; high: number; low: number; close: number; adjusted_close: number; volume: number;
  daily_return: number | null; log_return: number | null; cumulative_return: number;
  moving_average: number | null; rolling_return: number | null; rolling_volatility: number | null; drawdown: number;
}
export interface Analysis {
  snapshot_saved: boolean;
  analysis_id: string; generated_at: string;
  parameters: {symbol: string; period: string; forecast_horizon: number; annual_risk_free: number};
  company: {symbol: string; name: string; exchange: string | null; currency: string | null; sector: string | null;
    industry: string | null; market_cap: number | null; trailing_pe: number | null; forward_pe: number | null;
    price_to_book: number | null; revenue_growth: number | null; return_on_equity: number | null;
    latest_close: number; adjusted_close: number; daily_change: number};
  quality: {rows: number; start: string; end: string; stale_days: number; possible_missing_weekdays: number; warnings: string[]; handling: string};
  returns: {total_return: number; annualized_return: number; annualized_volatility: number; observations: number};
  risk: {downside_deviation: number; maximum_drawdown: number; sharpe: number | null; sortino: number | null;
    historical_var_95: number; expected_shortfall_95: number; normal_var_95: number; level: string; assumptions: string[]};
  statistics: {mean: number; median: number; variance: number; standard_deviation: number; skewness: number | null;
    excess_kurtosis: number | null; autocorrelation_lag1: number | null;
    normality: {name: string; statistic: number | null; p_value: number | null; interpretation: string}; histogram: {return: number; count: number}[]};
  benchmark: null | {symbol: string; beta: number | null; correlation: number | null; relative_return: number;
    methodology: string; series: {date: string; asset: number; benchmark: number}[]};
  forecast: {selected_model: string; baseline_model: string; horizon: number; training_start: string; training_end: string;
    validation_start: string; validation_end: string; holdout_start: string; holdout_end: string;
    methodology: string; limitations: string[]; selected_beats_naive_holdout: boolean;
    models: Record<string, {validation: Metrics; holdout: Metrics}>; predictions: {step: number; date: string; value: number}[]};
  recommendation: {action: string; score: number; signal_agreement: number;
    signals: {name: string; score: number | null; weight: number; evidence: string}[];
    positive_factors: string[]; negative_factors: string[]; risk_factors: string[]; explanation: string; confidence_definition: string};
  history: HistoryPoint[]; news: {headline: string; source: string | null; date: string | null; url: string | null; summary: string | null}[];
  interpretation: {status: string; text: string; model: string | null};
  provenance: {source: string; fetched_at: string; cached: boolean; input_sha256: string; duration_seconds: number; versions: Record<string, string>; assumptions: string[]};
  warnings: string[];
}

export interface RAGCitation {
  chunk_id: string;
  ticker: string;
  document_title: string;
  document_type: string;
  fiscal_year: number;
  filing_date: string;
  section: string;
  page: number | null;
  source_url: string;
  score: number;
  verified: boolean;
}

export interface RAGEvidence {
  chunk_id: string;
  section: string;
  page: number | null;
  fiscal_year: number;
  document_type: string;
  document_title: string;
  source_url: string;
  score: number;
  excerpt: string;
  parent_context?: string | null;
}

export type RetrievalStrategy = 'bm25' | 'tfidf' | 'dense' | 'hybrid' | 'rrf' | 'rrf_mmr' | 'rrf_reranked';

export interface RAGResponse {
  status: 'answered' | 'insufficient_evidence' | 'no_documents' | 'blocked';
  answer_mode: 'siliconflow_llm' | 'extractive_fallback' | 'extractive';
  confidence: 'high' | 'medium' | 'low' | 'none';
  abstained: boolean;
  conflicting_disclosures: string[];
  ticker: string;
  answer: string;
  extracted_passages: string[];
  citations: RAGCitation[];
  evidence: RAGEvidence[];
  source_documents: Array<Record<string, string | number | null>>;
  retrieval: {
    strategy: RetrievalStrategy;
    backend: string;
    dense_backend: string;
    reranker_mode: string;
    candidates_considered: number;
    top_k_requested: number;
    chunks_retrieved: number;
    filters_applied: Record<string, string | number>;
    index_version: string | null;
    min_score_threshold: number | null;
    llm_used: boolean;
    llm_model: string | null;
    verified_free_only?: boolean;
  };
  latency: {
    retrieval_ms: number;
    rerank_ms: number;
    generation_ms: number;
    extraction_ms: number;
    total_ms: number;
  };
  token_usage?: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  } | null;
  warnings: string[];
}

export interface RAGStatus {
  ready: boolean;
  zero_cost_compliant?: boolean;
  mode: 'siliconflow_llm' | 'extractive';
  hosted_llm_enabled?: boolean;
  siliconflow_verified_free?: boolean;
  llm_provider: string;
  llm_configured: boolean;
  llm_model: string;
  requires_api_key_for_llm: boolean;
  dense_index_ready?: boolean;
  dense_model?: string;
  reranker_model?: string;
  neural_reranker_enabled?: boolean;
  default_strategy: RetrievalStrategy;
  available_strategies: RetrievalStrategy[];
  available_tickers: string[];
  index_version: string | null;
  backend: string;
  chunk_count: number;
}
