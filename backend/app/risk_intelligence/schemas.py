"""Typed Pydantic schemas for Phase 4 Statistical Risk & Portfolio Intelligence."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ReturnDefinition = Literal["simple", "log", "price"]
PriceBasis = Literal["adjusted_close", "raw_close", "split_adjusted"]
CovEstimator = Literal["sample", "ledoit_wolf"]
VaRMethod = Literal["historical", "gaussian", "student_t", "ewma"]
RebalanceMode = Literal[
    "BUY_AND_HOLD", "MONTHLY_REBALANCE", "QUARTERLY_REBALANCE", "CONSTANT_WEIGHT"
]


class RiskProvenance(BaseModel):
    provider: str
    symbols: list[str]
    exchange: str = "NSE"
    retrieved_at: str
    start_date: str | None = None
    end_date: str | None = None
    observations: int
    return_definition: ReturnDefinition
    price_basis: PriceBasis
    calendar_version: str
    data_sha256: str
    corporate_action_warnings: list[str] = Field(default_factory=list)


class VolatilitySummary(BaseModel):
    annualization_factor: int = 252
    daily_volatility: float
    annualized_volatility: float
    rolling_20_latest: float | None = None
    rolling_60_latest: float | None = None
    rolling_252_latest: float | None = None
    ewma_daily: float | None = None
    ewma_annualized: float | None = None
    ewma_lambda: float = 0.94


class DownsideSummary(BaseModel):
    downside_deviation_daily: float
    downside_deviation_annualized: float
    semi_deviation_daily: float
    downside_frequency: float
    max_drawdown: float  # negative fraction e.g. -0.25 = -25%
    current_drawdown: float
    average_drawdown: float
    max_drawdown_duration_sessions: int
    max_recovery_duration_sessions: int | None = None
    currently_underwater: bool


class VaRCVaRMetric(BaseModel):
    horizon_days: int
    confidence_level: float
    observations: int
    overlapping: bool
    historical_var: float  # positive loss fraction e.g. 0.03 = 3% loss
    gaussian_var: float
    student_t_var: float | None = None
    ewma_var: float | None = None
    historical_cvar: float  # expected loss conditional on exceeding historical VaR
    sqrt_t_approx_var: float | None = None  # separately labelled approximation only
    method_note: str


class DistributionSummary(BaseModel):
    n: int
    mean_daily: float
    skewness: float | None = None
    excess_kurtosis: float | None = None
    extreme_loss_count_3pct: int
    extreme_loss_freq_3pct: float
    positive_days: int
    negative_days: int
    pos_neg_asymmetry_ratio: float | None = None


class RiskAdjustedSummary(BaseModel):
    annual_risk_free_rate: float | None = None
    sharpe_ratio: float | None = None
    sortino_ratio: float | None = None
    calmar_ratio: float | None = None
    mdd_adjusted_return: float | None = None
    benchmark_symbol: str | None = None
    beta: float | None = None
    alpha_annualized: float | None = None
    tracking_error_annualized: float | None = None
    information_ratio: float | None = None
    upside_capture: float | None = None
    downside_capture: float | None = None
    note: str


class BootstrapUncertainty(BaseModel):
    method: str = "moving_block_bootstrap"
    block_length: int
    resamples: int
    sample_size: int
    confidence_level: float = 0.95
    seed: int
    annualized_vol_ci: list[float]
    var_95_ci: list[float]
    cvar_95_ci: list[float]
    max_drawdown_ci: list[float]
    limitations: str


class AssetRiskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ticker: str = Field(min_length=1, max_length=32)
    period: Literal["1y", "2y", "5y"] = "5y"
    return_definition: ReturnDefinition = "simple"
    price_basis: PriceBasis = "adjusted_close"
    annualization_factor: int = Field(default=252, ge=1, le=365)
    annual_risk_free_rate: float | None = Field(default=None, ge=0.0, le=0.30)
    benchmark_ticker: str | None = Field(default=None, max_length=32)
    bootstrap_resamples: int = Field(default=250, ge=0, le=1000)

    @field_validator("ticker")
    @classmethod
    def norm_t(cls, v: str) -> str:
        return v.strip().upper()


class AssetRiskResponse(BaseModel):
    analysis_id: str
    code_version: str = "phase4-1.0.0"
    ticker: str
    risk_type: str = "historical_estimated_market_risk"
    provenance: RiskProvenance
    total_return: float
    annualized_return: float
    volatility: VolatilitySummary
    downside: DownsideSummary
    var_cvar: list[VaRCVaRMetric]
    distribution: DistributionSummary
    risk_adjusted: RiskAdjustedSummary
    uncertainty: BootstrapUncertainty | None = None
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    generated_at: str


class PortfolioHolding(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ticker: str = Field(min_length=1, max_length=32)
    weight: float = Field(ge=-5.0, le=5.0)
    sector: str = Field(default="Unspecified", max_length=64)
    industry: str = Field(default="Unspecified", max_length=64)
    asset_class: str = Field(default="Equity", max_length=32)
    currency: str = Field(default="INR", max_length=8)
    exchange: str = Field(default="NSE", max_length=16)

    @field_validator("ticker")
    @classmethod
    def norm_h(cls, v: str) -> str:
        return v.strip().upper()


class PortfolioRiskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    holdings: list[PortfolioHolding] = Field(min_length=1, max_length=30)
    cash_weight: float = Field(default=0.0, ge=0.0, le=1.0)
    period: Literal["1y", "2y", "5y"] = "5y"
    return_definition: ReturnDefinition = "simple"
    price_basis: PriceBasis = "adjusted_close"
    cov_estimator: CovEstimator = "ledoit_wolf"
    annual_risk_free_rate: float | None = Field(default=None, ge=0.0, le=0.30)
    allow_short_or_leverage: bool = False
    rebalance_mode: RebalanceMode = "BUY_AND_HOLD"
    annual_cash_return: float = Field(default=0.0, ge=-0.10, le=0.30)
    transaction_cost_bps: float = Field(default=0.0, ge=0.0, le=500.0)
    slippage_bps: float = Field(default=0.0, ge=0.0, le=500.0)


class AssetContribution(BaseModel):
    ticker: str
    weight: float
    sector: str
    marginal_contribution: float
    component_contribution: float
    pct_contribution: float


class ConcentrationSummary(BaseModel):
    top_1_exposure: float
    top_5_exposure: float
    hhi_equity: float
    effective_num_positions: float
    sector_exposure: dict[str, float]
    industry_exposure: dict[str, float]
    asset_class_exposure: dict[str, float]
    cash_weight: float
    correlation_warnings: list[str] = Field(default_factory=list)
    note: str = "Concentration metrics measure exposure clustering, NOT issuer default risk."


class CovarianceSummary(BaseModel):
    estimator: CovEstimator
    shrinkage_coefficient: float | None = None
    complete_case_observations: int
    window_start: str | None = None
    window_end: str | None = None
    pairwise_observations: dict[str, dict[str, int]]
    tickers: list[str]
    covariance_matrix_annualized: list[list[float]]
    correlation_matrix: list[list[float]]
    stability_warnings: list[str] = Field(default_factory=list)


class PortfolioRiskResponse(BaseModel):
    analysis_id: str
    code_version: str = "phase4-1.0.0"
    risk_type: str = "historical_estimated_portfolio_risk"
    provenance: RiskProvenance
    normalized_weights: dict[str, float]
    cash_weight: float
    total_return: float
    annualized_return: float
    portfolio_volatility_annualized: float
    portfolio_variance_annualized: float
    downside: DownsideSummary
    var_cvar: list[VaRCVaRMetric]
    covariance: CovarianceSummary
    contributions: list[AssetContribution]
    contributions_sum: float
    reconciliation_diff: float
    reconciled: bool
    concentration: ConcentrationSummary
    risk_adjusted: RiskAdjustedSummary
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    generated_at: str


class HypotheticalShock(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    broad_equity_shock: float = Field(default=0.0, ge=-0.95, le=1.0)
    sector_shocks: dict[str, float] = Field(default_factory=dict)
    ticker_shocks: dict[str, float] = Field(default_factory=dict)
    interest_rate_bps: float = Field(default=0.0, ge=-500, le=500)
    fx_shock_pct: float = Field(default=0.0, ge=-0.5, le=0.5)


class StressTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    holdings: list[PortfolioHolding] = Field(min_length=1, max_length=30)
    cash_weight: float = Field(default=0.0, ge=0.0, le=1.0)
    period: Literal["1y", "2y", "5y"] = "5y"
    hypothetical_scenarios: list[HypotheticalShock] = Field(default_factory=list, max_length=10)
    reverse_stress_target_loss: float = Field(default=0.20, ge=0.01, le=0.95)


class VaRBacktestResult(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    confidence_level: float
    method: VaRMethod
    observations: int
    train_window: int
    exception_count: int
    exception_rate: float
    expected_rate: float
    expected_exceptions: float
    significance_level: float = 0.05
    transition_counts: dict[str, int] = Field(default_factory=dict)
    kupiec_lr_stat: float | None = None
    kupiec_pvalue: float | None = None
    kupiec_pass: bool | None = None
    kupiec_interpretation: str = ""
    christoffersen_lr_ind: float | None = None
    christoffersen_pvalue: float | None = None
    christoffersen_interpretation: str = ""
    conditional_coverage_lr: float | None = None
    conditional_coverage_pvalue: float | None = None
    conditional_coverage_interpretation: str = ""
    es_z2_stat: float | None = None
    es_z2_pvalue: float | None = None
    es_tail_observations: int = 0
    es_expected_tail_loss: float | None = None
    es_realized_tail_loss: float | None = None
    es_null_hypothesis: str = (
        "H0: E[Z2] = 0 (correctly calibrated ES) vs H1: E[Z2] < 0 (under-estimated tail risk)."
    )
    es_calibration_method: str = "one_sided_bootstrap_z2_reference"
    es_bootstrap_resamples: int = 0
    es_bootstrap_seed: int = 42
    es_interpretation: str = ""
    es_note: str
    low_power_warning: str | None = None
    recent_exceptions: list[dict[str, Any]] = Field(default_factory=list)


class PortfolioValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    holdings: list[PortfolioHolding] = Field(min_length=1, max_length=30)
    cash_weight: float = Field(default=0.0, ge=0.0, le=1.0)
    period: Literal["1y", "2y", "5y"] = "5y"
    train_window: int = Field(default=252, ge=60, le=750)
    confidence_level: float = Field(default=0.95, ge=0.80, le=0.995)
    method: VaRMethod = "historical"
