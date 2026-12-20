"""Typed Pydantic schemas for Phase 3 Forecast Integrity & Honest Statistical Validation."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TargetType = Literal["adjusted_price", "log_return", "volatility"]
Horizon = Literal[1, 5, 20, 60]
ValidationMode = Literal["expanding", "rolling", "holdout"]
ModelTrustStatus = Literal[
    "BASELINE_ONLY",
    "OUTPERFORMS_BASELINE",
    "NO_DEMONSTRATED_EDGE",
    "INSUFFICIENT_DATA",
    "VALIDATION_FAILED",
]
RegimeLabel = Literal["high_vol", "low_vol", "rising", "falling", "sideways"]


class MarketDataProvenance(BaseModel):
    provider: str
    symbol: str
    exchange: str
    retrieved_at: str
    start_date: str
    end_date: str
    adjustment_method: str = "split_and_dividend_adjusted_close"
    data_sha256: str
    missing_data_treatment: str = "no_forward_fill_across_large_gaps"
    observations: int


class MarketDataQualityReport(BaseModel):
    valid: bool
    observations: int
    start_date: str | None = None
    end_date: str | None = None
    duplicate_timestamps: int = 0
    non_monotonic_count: int = 0
    non_positive_prices: int = 0
    missing_observations: int = 0
    holiday_or_short_gaps: int = 0
    large_gaps: list[dict[str, Any]] = Field(default_factory=list)
    extreme_discontinuities: list[dict[str, Any]] = Field(default_factory=list)
    stale_days: int = 0
    timezone_info: str = "exchange_local_normalized"
    quality_flags: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    provenance: MarketDataProvenance | None = None


class PriceMetrics(BaseModel):
    n: int
    mae: float
    rmse: float
    smape: float | None = None
    mase: float | None = None
    bias: float


class ReturnMetrics(BaseModel):
    n: int
    mae: float
    rmse: float
    directional_accuracy: float
    mean_error: float
    baseline_relative_rmse_improvement: float | None = None


class VolatilityMetrics(BaseModel):
    n: int
    mae: float
    rmse: float
    qlike: float | None = None


class IntervalMetrics(BaseModel):
    n: int
    coverage_80: float
    coverage_95: float
    avg_width_80: float
    avg_width_95: float
    interval_score_80: float
    interval_score_95: float
    calibration_note: str


class DiagnosticReport(BaseModel):
    n: int
    residual_mean: float
    residual_std: float
    residual_skewness: float | None = None
    residual_excess_kurtosis: float | None = None
    acf_lags: dict[str, float] = Field(default_factory=dict)
    ljung_box_q: float | None = None
    ljung_box_pvalue: float | None = None
    ljung_box_note: str
    arch_lm_stat: float | None = None
    arch_lm_pvalue: float | None = None
    heteroskedasticity_detected: bool | None = None
    variance_ratio_q2: float | None = None
    stationarity_note: str
    cusum_max_abs: float | None = None
    structural_break_flag: bool = False
    lag1_error_persistence: float | None = None


class DieboldMarianoResult(BaseModel):
    model: str
    baseline: str
    n: int
    horizon: int
    mean_loss_diff: float
    improvement_ci_95: list[float] | None = None
    dm_stat: float | None = None
    p_value: float | None = None
    holm_adjusted_p_value: float | None = None
    statistically_significant: bool = False
    outperforms_baseline: bool = False
    assumptions_note: str


class RegimePerformance(BaseModel):
    regime: str
    n: int
    mae: float | None = None
    rmse: float | None = None
    baseline_rmse: float | None = None
    underpowered: bool = False
    note: str


class ModelComparisonRow(BaseModel):
    model: str
    is_baseline: bool
    description: str
    trust_status: ModelTrustStatus
    price_metrics: PriceMetrics | None = None
    return_metrics: ReturnMetrics | None = None
    volatility_metrics: VolatilityMetrics | None = None
    interval_metrics: IntervalMetrics | None = None
    dm_test: DieboldMarianoResult | None = None
    diagnostics: DiagnosticReport | None = None
    calibration_comparison: list[dict[str, Any]] = Field(default_factory=list)
    regimes: list[RegimePerformance] = Field(default_factory=list)


class ForecastOriginPoint(BaseModel):
    model: str
    origin_date: str
    target_date: str
    horizon: int
    actual: float
    predicted: float
    baseline_predicted: float
    lower_80: float | None = None
    upper_80: float | None = None
    lower_95: float | None = None
    upper_95: float | None = None
    regime_at_origin: str
    phase: Literal["validation", "holdout"]


class LiveForecastPoint(BaseModel):
    step: int
    target_date_estimate: str
    predicted: float
    lower_80: float | None = None
    upper_80: float | None = None
    lower_95: float | None = None
    upper_95: float | None = None


class ForecastValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ticker: str = Field(min_length=1, max_length=32)
    target: TargetType = "adjusted_price"
    horizon: Horizon = 5
    validation_mode: ValidationMode = "expanding"
    period: Literal["1y", "2y", "5y"] = "5y"
    rolling_window: int | None = Field(default=160, ge=60, le=1000)
    models: list[str] = Field(default_factory=list, max_length=8)
    seasonal_period: int | None = Field(default=None, ge=2, le=60)
    max_origins: int = Field(default=120, ge=4, le=300)

    @field_validator("ticker")
    @classmethod
    def norm_ticker(cls, v: str) -> str:
        return v.strip().upper()


class ForecastRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ticker: str = Field(min_length=1, max_length=32)
    target: TargetType = "adjusted_price"
    horizon: Horizon = 5
    model: str = "naive_random_walk"
    period: Literal["1y", "2y", "5y"] = "2y"
    validation_mode: ValidationMode = "expanding"

    @field_validator("ticker")
    @classmethod
    def norm_ticker(cls, v: str) -> str:
        return v.strip().upper()


class ForecastValidationResponse(BaseModel):
    run_id: str
    code_version: str = "phase3.1-1.0.0"
    calendar_version: str = "nse-cal-2024-2027-v1"
    ticker: str
    exchange: str
    target: TargetType
    horizon: int
    validation_mode: ValidationMode
    baseline_model: str
    overall_trust_status: ModelTrustStatus
    headline_conclusion: str
    evaluation_start: str | None = None
    evaluation_end: str | None = None
    origins_evaluated: int = 0
    holdout_origins: int = 0
    data_quality: MarketDataQualityReport
    model_results: list[ModelComparisonRow] = Field(default_factory=list)
    sample_origins: list[ForecastOriginPoint] = Field(default_factory=list)
    forward_forecast: list[LiveForecastPoint] = Field(default_factory=list)
    corporate_action_warnings: list[str] = Field(default_factory=list)
    corporate_action_metadata: dict[str, Any] = Field(default_factory=dict)
    data_adjustment_note: str = (
        "Uses Yahoo Finance split-and-dividend adjusted closing prices (retroactively adjusted, "
        "NOT exchange-certified point-in-time ticks)."
    )
    sample_size_warning: str | None = None
    limitations: list[str] = Field(default_factory=list)
    generated_at: str
    llm_used: bool = False
