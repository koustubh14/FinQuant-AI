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

export interface IndiaCorporateEvent {
  event_type: string;
  effective_date: string;
  record_date: string | null;
  summary: string;
  impact_note: string;
  source_url: string | null;
}

export interface IndiaCompany {
  company_id: string;
  legal_issuer: string;
  nse_symbol: string;
  bse_code: string | null;
  isin: string | null;
  cin: string | null;
  exchange: string;
  sector: string;
  industry: string;
  official_ir_url: string;
  official_exchange_urls: Record<string, string>;
  aliases: string[];
  corporate_events: IndiaCorporateEvent[];
  identity_note: string | null;
}

export interface IndiaDocument {
  document_id: string;
  company_id: string;
  legal_issuer: string;
  ticker: string;
  exchange: string;
  isin: string | null;
  document_type: string;
  financial_year: string;
  reporting_period_start: string | null;
  reporting_period_end: string | null;
  publication_date: string | null;
  filing_date: string | null;
  standalone_or_consolidated: string;
  document_title: string;
  source_url: string | null;
  downloaded_at: string | null;
  sha256_checksum: string | null;
  file_format: string;
  page_count: number | null;
  extraction_status: string;
  extraction_method: string | null;
  empty_pages: number[];
  ocr_required_pages: number[];
  failure_reason: string | null;
}

export interface IndiaEvidenceItem {
  chunk_id: string;
  parent_chunk_id: string | null;
  company_id: string;
  ticker: string;
  legal_issuer: string;
  document_id: string;
  document_title: string;
  document_type: string;
  financial_year: string;
  reporting_period: string | null;
  consolidated_or_standalone: string;
  section: string;
  subsection: string | null;
  page_start: number | null;
  page_end: number | null;
  chunk_type: string;
  table_title: string | null;
  units: string | null;
  source_url: string | null;
  score: number;
  rank: number;
  excerpt: string;
  parent_context: string | null;
  lineage: {
    query: string;
    chunk_id: string;
    parent_chunk_id: string | null;
    section: string;
    page_start: number | null;
    page_end: number | null;
    document_id: string;
    document_title: string;
    source_url: string | null;
    document_checksum: string | null;
    publication_date: string | null;
    retrieved_at: string | null;
  };
}

export interface IndiaSearchResponse {
  status: string;
  evidence_note: string;
  query: string;
  tickers_searched: string[];
  filters_applied: Record<string, unknown>;
  strategy_requested: RetrievalStrategy;
  dense_backend: string;
  reranker_mode: string;
  llm_used: boolean;
  deterministic_calculation_available: boolean;
  candidates_considered: number;
  retrieval_ms: number;
  rerank_ms: number;
  results: IndiaEvidenceItem[];
  warnings: string[];
}

export interface IndiaCorpusStatus {
  phase: string;
  zero_cost_compliant: boolean;
  hosted_llm_enabled: boolean;
  companies_registered: number;
  documents_in_manifest: number;
  chunks_indexed: number;
  failed_or_pending_documents: number;
  index_manifest: {
    corpus_version: string;
    chunking_version: string;
    embedding_model: string;
    embedding_dimension: number | null;
    reranker_model: string;
    index_created_at: string;
    source_document_count: number;
    indexed_document_count: number;
    failed_document_count: number;
    indexed_chunk_count: number;
    dense_index_ready: boolean;
    companies_indexed: string[];
    financial_years_indexed: string[];
  } | null;
}

// --- Phase 2: Financial Intelligence & Deterministic Claim Verification ---

export type FinancialStatementType = 'income_statement' | 'balance_sheet' | 'cash_flow' | 'banking';
export type ClaimVerdict =
  | 'SUPPORTED'
  | 'CONTRADICTED'
  | 'PARTIALLY_SUPPORTED'
  | 'INSUFFICIENT_EVIDENCE'
  | 'NOT_COMPARABLE'
  | 'INVALID_CLAIM';

export interface FinancialCitationRef {
  chunk_id: string | null;
  document_id: string;
  document_title: string | null;
  ticker: string;
  financial_year: string;
  page: number | null;
  section: string | null;
  source_url: string | null;
  document_checksum: string | null;
  verified: boolean;
  excerpt: string | null;
}

export interface FinancialFact {
  fact_id: string;
  company_id: string;
  legal_issuer: string;
  ticker: string;
  document_id: string;
  source_document_type: string;
  source_document_url: string | null;
  source_checksum: string | null;
  source_page: number | null;
  source_section: string;
  source_chunk_id: string | null;
  table_title: string | null;
  original_line_item: string;
  normalized_metric: string;
  statement_type: FinancialStatementType;
  raw_value: string;
  normalized_value: string;
  currency: string;
  unit: string;
  scale: string;
  financial_year: string;
  fiscal_quarter: string | null;
  consolidated_or_standalone: string;
  accounting_standard: string;
  audit_status: string;
  restatement_status: string;
  extraction_confidence: number;
  extraction_method: string;
  validation_status: string;
  version: number;
  extracted_at: string;
  notes: string | null;
  review_status?: string;
  human_verified?: boolean;
  human_corrected_value?: string | null;
  human_corrected_metric?: string | null;
  last_reviewer_id?: string | null;
  last_reviewed_at?: string | null;
}

export type ReviewAuthMode = 'disabled' | 'token_protected' | 'development_unauthenticated';

export interface FactReviewQueueResponse {
  total: number;
  returned: number;
  human_verified_count: number;
  flagged_count: number;
  auth_mode: ReviewAuthMode;
  auth_notice: string;
  write_enabled: boolean;
  items: FactReviewQueueItem[];
}

export interface FactReviewQueueItem extends FinancialFact {
  accounting_origin: string;
  supporting_passage: string | null;
  table_or_section: string;
}

export type FactReviewAction =
  | 'confirm'
  | 'reject'
  | 'correct_value'
  | 'correct_metric'
  | 'flag_ambiguous_unit'
  | 'flag_incorrect_period';

export interface FactReviewRecord {
  review_id: string;
  fact_id: string;
  action: FactReviewAction;
  resulting_status: string;
  reviewer_id: string;
  reason: string;
  original_raw_value: string;
  original_metric: string;
  corrected_raw_value: string | null;
  corrected_metric: string | null;
  source_page_checked: number | null;
  reviewed_at: string;
}

export interface FinancialStatementRow {
  normalized_metric: string;
  display_name: string;
  original_line_item: string;
  period_values: Record<string, string>;
  period_raw_values: Record<string, string>;
  currency: string;
  unit: string;
  accounting_standard: string;
  audit_status: string;
  fact_ids: Record<string, string>;
  source_pages: Record<string, number | null>;
}

export interface FinancialStatementResponse {
  ticker: string;
  company_id: string;
  legal_issuer: string;
  statement_type: FinancialStatementType;
  basis: string;
  periods: string[];
  currency: string | null;
  unit: string | null;
  accounting_standards: string[];
  rows: FinancialStatementRow[];
  warnings: string[];
  is_banking_issuer: boolean;
}

export interface ComputedFinancialMetric {
  metric_id: string;
  company_id: string;
  ticker: string;
  normalized_metric: string;
  display_name: string;
  formula_id: string;
  formula_version: string;
  formula_expression: string;
  value: string | null;
  unit: string;
  reporting_period: string;
  comparison_period: string | null;
  consolidated_or_standalone: string;
  accounting_standard: string;
  currency: string;
  input_fact_ids: string[];
  source_document_ids: string[];
  source_chunk_ids: string[];
  calculated_at: string;
  validation_status: string;
  alternative_definition: string | null;
  warnings: string[];
  citations: FinancialCitationRef[];
}

export interface FinancialMetricsResponse {
  ticker: string;
  financial_year: string;
  comparison_year: string | null;
  basis: string;
  is_banking_issuer: boolean;
  metrics_count: number;
  metrics: ComputedFinancialMetric[];
  warnings: string[];
  llm_used: boolean;
}

export interface ClaimVerifyResponse {
  verdict: ClaimVerdict;
  claim: string;
  ticker: string | null;
  company_id: string | null;
  metric: string | null;
  reporting_period: string | null;
  comparison_period: string | null;
  basis: string;
  claim_direction: string | null;
  claimed_value: string | null;
  claimed_unit: string | null;
  calculated_value: string | null;
  calculated_unit: string | null;
  tolerance_applied: string | null;
  explanation: string;
  underlying_facts: FinancialFact[];
  computed_metric: ComputedFinancialMetric | null;
  formula: string | null;
  input_fact_ids: string[];
  citations: FinancialCitationRef[];
  comparability_warnings: string[];
  corporate_action_warnings?: string[];
  data_adjustment_note?: string;
  sample_size_warning?: string | null;
  limitations: string[];
  llm_used: boolean;
}

export interface FinancialCoverageResponse {
  ticker: string;
  company_id: string | null;
  legal_issuer: string | null;
  sector: string | null;
  is_banking_issuer: boolean;
  documents_registered: number;
  documents_extracted: number;
  documents_missing_or_failed: number;
  facts_extracted: number;
  metrics_available: string[];
  financial_years_covered: string[];
  quarters_covered: string[];
  bases_covered: string[];
  accounting_standards: string[];
  audit_statuses: Record<string, number>;
  coverage_level: 'substantial' | 'partial' | 'limited' | 'none';
  overall_quality_score: number | null;
  quality_score_reason: string | null;
  missing_metrics: string[];
  supported_formulas: string[];
  unsupported_formulas: string[];
  not_applicable_formulas: string[];
  period_coverage: Record<
    string,
    { facts_count: number; bases: string[]; statements: string[]; human_verified: number }
  >;
  human_verified_facts: number;
  flagged_facts: number;
  source_notes: string[];
  missing_gaps: string[];
  last_extracted_at: string | null;
}

// --- Phase 3: Forecast Integrity & Honest Statistical Validation ---

export type ForecastTargetType = 'adjusted_price' | 'log_return' | 'volatility';
export type ForecastValidationMode = 'expanding' | 'rolling' | 'holdout';
export type ModelTrustStatus =
  | 'BASELINE_ONLY'
  | 'OUTPERFORMS_BASELINE'
  | 'NO_DEMONSTRATED_EDGE'
  | 'INSUFFICIENT_DATA'
  | 'VALIDATION_FAILED';

export interface ForecastModelRow {
  model: string;
  is_baseline: boolean;
  description: string;
  trust_status: ModelTrustStatus;
  price_metrics: { n: number; mae: number; rmse: number; smape: number | null; mase: number | null; bias: number } | null;
  return_metrics: {
    n: number;
    mae: number;
    rmse: number;
    directional_accuracy: number;
    mean_error: number;
    baseline_relative_rmse_improvement: number | null;
  } | null;
  volatility_metrics: { n: number; mae: number; rmse: number; qlike: number | null } | null;
  interval_metrics: {
    n: number;
    coverage_80: number;
    coverage_95: number;
    avg_width_80: number;
    avg_width_95: number;
    interval_score_80: number;
    interval_score_95: number;
    calibration_note: string;
  } | null;
  dm_test: {
    model: string;
    baseline: string;
    n: number;
    horizon: number;
    mean_loss_diff: number;
    improvement_ci_95?: number[] | null;
    dm_stat: number | null;
    p_value: number | null;
    holm_adjusted_p_value: number | null;
    statistically_significant: boolean;
    outperforms_baseline: boolean;
    assumptions_note: string;
  } | null;
  diagnostics: {
    n: number;
    residual_mean: number;
    residual_std: number;
    ljung_box_q: number | null;
    ljung_box_pvalue: number | null;
    ljung_box_note: string;
    arch_lm_pvalue: number | null;
    heteroskedasticity_detected: boolean | null;
    variance_ratio_q2: number | null;
    stationarity_note: string;
    cusum_max_abs: number | null;
    structural_break_flag: boolean;
    lag1_error_persistence: number | null;
  } | null;
  regimes: Array<{
    regime: string;
    n: number;
    mae: number | null;
    rmse: number | null;
    baseline_rmse: number | null;
    underpowered: boolean;
    note: string;
  }>;
  calibration_comparison?: Array<{
    method: string;
    n: number;
    coverage_80?: number;
    coverage_80_ci_95?: number[];
    coverage_95?: number;
    coverage_95_ci_95?: number[];
    avg_width_95?: number;
    interval_score_95?: number;
    note: string;
  }>;
}

export interface ForecastValidationResponse {
  run_id: string;
  code_version: string;
  calendar_version?: string;
  ticker: string;
  exchange: string;
  target: ForecastTargetType;
  horizon: number;
  validation_mode: ForecastValidationMode;
  baseline_model: string;
  overall_trust_status: ModelTrustStatus;
  headline_conclusion: string;
  evaluation_start: string | null;
  evaluation_end: string | null;
  origins_evaluated: number;
  holdout_origins: number;
  data_quality: {
    valid: boolean;
    observations: number;
    start_date: string | null;
    end_date: string | null;
    duplicate_timestamps: number;
    missing_observations: number;
    holiday_or_short_gaps: number;
    stale_days: number;
    quality_flags: string[];
    errors: string[];
    provenance: { data_sha256: string; provider: string; adjustment_method: string } | null;
  };
  model_results: ForecastModelRow[];
  forward_forecast: Array<{
    step: number;
    target_date_estimate: string;
    predicted: number;
    lower_80: number | null;
    upper_80: number | null;
    lower_95: number | null;
    upper_95: number | null;
  }>;
  corporate_action_warnings?: string[];
  data_adjustment_note?: string;
  sample_size_warning?: string | null;
  limitations: string[];
  generated_at: string;
  llm_used: boolean;
}

// --- Phase 4: Statistical Risk & Portfolio Intelligence ---

export interface PortfolioHoldingInput {
  ticker: string;
  weight: number;
  sector: string;
  industry: string;
  exchange?: string;
}

export interface VaRCVaRMetric {
  horizon_days: number;
  confidence_level: number;
  observations: number;
  overlapping: boolean;
  historical_var: number;
  gaussian_var: number;
  student_t_var: number | null;
  ewma_var: number | null;
  historical_cvar: number;
  sqrt_t_approx_var: number | null;
}

export interface AssetRiskResponse {
  analysis_id: string;
  ticker: string;
  provenance: {
    provider: string;
    start_date: string | null;
    end_date: string | null;
    observations: number;
    calendar_version: string;
  };
  volatility: { annualized_volatility: number; ewma_annualized: number | null };
  downside: { max_drawdown: number; max_drawdown_duration_sessions: number };
  var_cvar: VaRCVaRMetric[];
  distribution: { skewness: number | null; excess_kurtosis: number | null };
  risk_adjusted: { beta: number | null; sharpe_ratio: number | null };
  warnings: string[];
}

export interface PortfolioRiskResponse {
  analysis_id: string;
  portfolio_volatility_annualized: number;
  cash_weight: number;
  contributions_sum: number;
  reconciliation_diff: number;
  reconciled: boolean;
  downside: { max_drawdown: number };
  covariance: {
    estimator: string;
    shrinkage_coefficient: number | null;
    complete_case_observations: number;
  };
  contributions: Array<{
    ticker: string;
    weight: number;
    sector: string;
    marginal_contribution: number;
    component_contribution: number;
    pct_contribution: number;
  }>;
  concentration: {
    hhi_equity: number;
    effective_num_positions: number;
    note: string;
  };
  provenance: {
    provider: string;
    start_date: string | null;
    end_date: string | null;
    observations: number;
    calendar_version: string;
  };
  warnings: string[];
}

export interface VaRBacktestResult {
  confidence_level: number;
  method: string;
  observations: number;
  exception_count: number;
  expected_exceptions: number;
  significance_level?: number;
  transition_counts?: Record<string, number>;
  kupiec_pvalue: number | null;
  kupiec_pass: boolean | null;
  kupiec_interpretation?: string;
  christoffersen_pvalue: number | null;
  christoffersen_interpretation?: string;
  conditional_coverage_pvalue?: number | null;
  conditional_coverage_interpretation?: string;
  es_z2_stat: number | null;
  es_z2_pvalue?: number | null;
  es_tail_observations?: number;
  es_expected_tail_loss?: number | null;
  es_realized_tail_loss?: number | null;
  es_interpretation?: string;
  es_note: string;
  low_power_warning: string | null;
}

// --- Phase 5: Unified Research & Decision Intelligence Platform ---

export type CapabilityState =
  | 'AVAILABLE'
  | 'PARTIALLY_AVAILABLE'
  | 'MISSING_DATA'
  | 'INACCESSIBLE'
  | 'STALE'
  | 'NOT_APPLICABLE';

export type NumericClaimTag =
  | 'SOURCE_FACT'
  | 'NORMALIZED_FACT'
  | 'CALCULATED_METRIC'
  | 'MODEL_ESTIMATE'
  | 'USER_ASSUMPTION'
  | 'HYPOTHETICAL_SCENARIO';

export interface NumericClaim {
  claim_id: string;
  tag: NumericClaimTag;
  label: string;
  value: string;
  unit: string;
  currency: string | null;
  reporting_period: string | null;
  legal_issuer: string;
  basis: string | null;
  accounting_standard: string | null;
  source_document_id: string | null;
  source_page: number | null;
  source_chunk_id: string | null;
  formula_id: string | null;
  notes: string | null;
}

export interface ResearchContext {
  research_id: string;
  company_id: string;
  legal_issuer: string;
  ticker: string;
  exchange: string;
  isin: string | null;
  research_as_of_date: string;
  data_retrieved_at: string;
  reporting_period: string;
  selected_document_ids: string[];
  source_manifest_version: string;
  financial_fact_snapshot_version: string;
  financial_fact_content_sha256?: string | null;
  forecast_run_ids: string[];
  risk_analysis_ids: string[];
  formula_versions?: Record<string, string>;
  report_template_version?: string;
  upstream_snapshot_status?: Record<string, string>;
  configuration_version: string;
}

export interface CoverageIndicators {
  official_filings: CapabilityState;
  financial_statements: CapabilityState;
  banking_metrics: CapabilityState;
  historical_prices: CapabilityState;
  forecast_validation: CapabilityState;
  risk_analysis: CapabilityState;
  human_reviewed_facts: CapabilityState;
}

export interface DashboardCompanySummary {
  company_id: string;
  legal_issuer: string;
  ticker: string;
  sector: string;
  is_banking_issuer: boolean;
  is_active: boolean;
  predecessor_company_id: string | null;
  filings_extracted: number;
  filings_registered: number;
  filings_inaccessible: number;
  facts_extracted: number;
  human_verified_facts: number;
  accounting_standards: string[];
  accounting_origins: string[];
  indicators: CoverageIndicators;
  overall_quality_score: number | null;
  quality_score_reason: string;
  missing_data_notices: string[];
}

export interface DashboardSummaryResponse {
  phase: string;
  generated_at: string;
  company_count: number;
  companies: DashboardCompanySummary[];
  overall_quality_score_policy: string;
  llm_used: boolean;
  zero_cost_compliant: boolean;
}

export interface RuntimeCapabilities {
  runtime_environment: string;
  persistence_enabled: boolean;
  review_auth_mode: string;
  packages_available: Record<string, boolean>;
  artifacts_present: Record<string, boolean>;
  vercel_include_files: string | null;
  serverless_limitations: string[];
}

export interface PersistedReportSummary {
  research_id: string;
  ticker: string;
  company_id: string;
  reporting_period: string;
  report_sha256: string;
  overall_completeness: CapabilityState;
  generated_at: string;
}

export interface CompanyOverviewResponse {
  context: ResearchContext;
  sector: string;
  industry: string;
  bse_code: string | null;
  is_active: boolean;
  predecessor_company_id: string | null;
  valid_from: string | null;
  valid_until: string | null;
  corporate_events: Array<Record<string, unknown>>;
  identity_note: string | null;
  available_filings_count: number;
  total_manifest_filings: number;
  latest_reporting_period: string | null;
  last_successful_ingestion: string | null;
  capabilities: Array<{
    module: string;
    state: CapabilityState;
    summary: string;
    coverage_detail: Record<string, unknown>;
  }>;
  missing_data_notices: string[];
  llm_used: boolean;
}

export interface UnifiedResearchReport {
  research_id: string;
  report_sha256: string;
  content_sha256?: string;
  reproducibility_status?: 'SNAPSHOT_VERIFIED' | 'PARTIALLY_REPRODUCIBLE' | 'UNAVAILABLE';
  context: ResearchContext;
  executive_summary: string;
  overall_completeness: CapabilityState;
  sections: Array<{
    number: number;
    key: string;
    title: string;
    status: CapabilityState;
    data: Record<string, unknown>;
    warnings: string[];
    numeric_claims?: NumericClaim[];
    upstream_snapshot_ids?: string[];
  }>;
  all_numeric_claims?: NumericClaim[];
  markdown: string;
  disclaimer: string;
  llm_used: boolean;
  generated_at: string;
}

export interface RebalanceComparisonItem {
  mode: string;
  implied_rebalancing_assumption: string;
  rebalance_events: number;
  annualized_turnover: number;
  total_cost_drag_fraction: number;
  annual_cash_return_assumption: number;
  transaction_cost_bps: number;
  slippage_bps: number;
  gross: { total_return: number; annualized_return: number; annualized_volatility: number; max_drawdown: number; var_95_1d: number; cvar_95_1d: number };
  net: { total_return: number; annualized_return: number; annualized_volatility: number; max_drawdown: number; var_95_1d: number; cvar_95_1d: number };
}

// --- Phase 1 Market Terminal ---
export type FreshnessState =
  | 'Live'
  | 'Delayed'
  | 'End-of-day'
  | 'Historical'
  | 'Stale'
  | 'Unavailable';

export type HistoryRange = '1W' | '1M' | '3M' | '6M' | '1Y' | '3Y' | '5Y';

export interface MarketQuote {
  symbol: string;
  yahoo_symbol: string;
  name: string;
  exchange: string;
  sector: string | null;
  industry: string | null;
  isin: string | null;
  is_index: boolean;
  is_active: boolean;
  currency: string;
  price: number | null;
  previous_close: number | null;
  daily_change: number | null;
  daily_change_pct: number | null;
  return_1w_pct: number | null;
  return_1m_pct: number | null;
  return_3m_pct: number | null;
  market_cap: number | null;
  volume: number | null;
  sparkline: number[];
  as_of_ist: string | null;
  provider: string;
  freshness: FreshnessState;
  commercial_use_licensed: boolean;
  official_ir_url: string | null;
  corporate_action_note: string | null;
  error: string | null;
}

export interface TrackedUniverseSummary {
  label: string;
  tracked_count: number;
  advancing: number;
  declining: number;
  unchanged: number;
  unavailable: number;
  top_gainer: MarketQuote | null;
  top_decliner: MarketQuote | null;
  latest_as_of_ist: string | null;
}

export interface MarketOverviewResponse {
  indices: MarketQuote[];
  equities: MarketQuote[];
  tracked_universe_summary: TrackedUniverseSummary;
  provider: string;
  commercial_use_licensed: boolean;
  development_notice: string | null;
  generated_at_ist: string;
  cache_status: string;
  partial_failures: Array<{ symbol: string; error: string }>;
}

export interface MarketHistoryPoint {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number;
  volume: number | null;
}

export interface MarketHistoryResponse {
  symbol: string;
  yahoo_symbol: string;
  name: string;
  exchange: string;
  currency: string;
  range: HistoryRange;
  interval: string;
  is_intraday: boolean;
  supported_ranges: HistoryRange[];
  points: MarketHistoryPoint[];
  as_of_ist: string | null;
  freshness: FreshnessState;
  provider: string;
  commercial_use_licensed: boolean;
  warnings: string[];
  error: string | null;
}

export interface MarketSearchResult {
  symbol: string;
  yahoo_symbol: string;
  name: string;
  exchange: string;
  sector: string | null;
  isin: string | null;
  in_research_corpus: boolean;
  is_active: boolean;
  provider: string;
}

export interface MarketMoversResponse {
  label: string;
  gainers: MarketQuote[];
  decliners: MarketQuote[];
  most_active: MarketQuote[];
  volume_available: boolean;
  as_of_ist: string | null;
  provider: string;
  commercial_use_licensed: boolean;
  partial_failures: Array<{ symbol: string; error: string }>;
}

// --- Phase 2 India Research Synthesis ---
export interface IndiaResearchAskResponse {
  query: string;
  ticker: string | null;
  generation_status: 'generated' | 'unavailable' | 'insufficient_evidence' | 'blocked';
  generation_provider: string;
  answer: string | null;
  cited_chunk_ids: string[];
  invalid_citations_removed: string[];
  warnings: string[];
  evidence: IndiaEvidenceItem[];
  retrieval_ms: number;
}

// --- Phase 3 Commercial Foundations ---
export interface PlanDefinition {
  id: 'free' | 'pro' | 'team';
  name: string;
  tagline: string;
  price_monthly_inr: number;
  price_annual_inr: number;
  currency: string;
  price_status: string;
  watchlist_limit: number;
  monthly_research_queries: number;
  monthly_report_exports: number;
  max_portfolios: number;
  team_seats: number;
  export_enabled: boolean;
  features: string[];
}

export interface CommercialPlansResponse {
  plans: PlanDefinition[];
  checkout_enabled: boolean;
  payment_provider: string;
  price_note: string;
  waitlist_enabled: boolean;
}

// --- Full Indian NSE + BSE Security Master ---
export interface ExchangeListing {
  exchange: 'NSE' | 'BSE';
  symbol: string;
  scrip_code: string | null;
  series: string | null;
  segment: 'MAINBOARD' | 'SME';
  listing_status: 'active' | 'suspended' | 'delisted' | 'historical';
  listing_date: string | null;
  delisting_date: string | null;
  yahoo_symbol: string;
}

export interface SecurityResearchCoverage {
  in_research_corpus: boolean;
  company_id: string | null;
  filings_registered: number;
  filings_extracted: number;
  facts_extracted: number;
  human_verified_facts: number;
  accounting_basis: string[];
  official_ir_url: string | null;
  status_label: string;
}

export interface SecuritySummary {
  security_id: string;
  issuer_id: string;
  legal_name: string;
  display_name: string;
  nse_symbol: string | null;
  bse_symbol: string | null;
  bse_scrip_code: string | null;
  isin: string | null;
  exchange: 'NSE' | 'BSE' | 'NSE/BSE';
  series: string | null;
  instrument_type: string;
  security_type: string;
  market_segment: 'MAINBOARD' | 'SME';
  listing_status: 'active' | 'suspended' | 'delisted' | 'historical';
  is_active: boolean;
  is_sme: boolean;
  listing_date: string | null;
  delisting_date: string | null;
  face_value: number | null;
  sector: string | null;
  industry: string | null;
  aliases: string[];
  previous_symbols: string[];
  previous_names: string[];
  predecessor_id: string | null;
  successor_ids: string[];
  listings: ExchangeListing[];
  source: string;
  source_version: string;
  last_verified_at: string;
  market_data_provider: string;
  market_data_supported: boolean;
  commercial_use_licensed: boolean;
  research_coverage: SecurityResearchCoverage;
}

export interface SecurityListResponse {
  items: SecuritySummary[];
  total_matching: number;
  limit: number;
  next_cursor: string | null;
  snapshot_version: string;
  last_synced_at: string;
}

export interface SecuritySearchResponse {
  query: string;
  results: SecuritySummary[];
  total_matching: number;
  snapshot_version: string;
}

export interface SecuritySourceProvenance {
  name: string;
  url: string;
  status: 'ok' | 'failed' | 'skipped' | 'local_import';
  record_count: number;
  http_status: number | null;
  error: string | null;
  retrieved_at: string;
  licensing_note: string;
}

export interface SecurityStatsResponse {
  snapshot_version: string;
  checksum_sha256: string;
  last_synced_at: string;
  age_days: number;
  is_stale: boolean;
  stale_threshold_days: number;
  total_securities: number;
  unique_issuers: number;
  active_ordinary_equities: number;
  nse_listed_count: number;
  bse_listed_count: number;
  nse_only_count: number;
  bse_only_count: number;
  dual_listed_count: number;
  mainboard_count: number;
  sme_count: number;
  suspended_or_historical_count: number;
  excluded_non_equity_count: number;
  missing_isin_count: number;
  research_covered_issuers: number;
  filings_indexed_issuers: number;
  facts_indexed_issuers: number;
  market_data_provider: string;
  commercial_use_licensed: boolean;
  market_data_available_count: number | null;
  market_data_note: string;
  sources: SecuritySourceProvenance[];
}
