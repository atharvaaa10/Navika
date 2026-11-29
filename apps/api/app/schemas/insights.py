"""Pydantic request and response schemas for Phase 10 Insights and Goal Probability."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import COST_DRAG_DEFAULT_RETURN_PCT, COST_DRAG_DEFAULT_YEARS, MC_PATHS
from app.schemas.valuation import XirrResultSchema

# --- 1. SIP Health ---


class SipHealthItemSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sip_id: str
    scheme_code: int
    fund_name: str
    status: str
    health_label: Literal["healthy", "attention", "at_risk"]
    expected_installments: int
    executed: int
    skipped: int
    pending_delayed: int
    missed: int
    adherence_pct: str | None
    current_streak: int
    total_invested: str
    units_acquired: str
    next_due_date: str | None


class SipHealthSummarySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_sips: int
    healthy_count: int
    attention_count: int
    at_risk_count: int
    expected_installments: int
    executed: int
    skipped: int
    pending_delayed: int
    missed: int
    overall_adherence_pct: str | None


class SipStopWhatIfSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    monthly_amount: str
    months_total: int
    stop_after_months: int
    annual_return_pct: str
    stopped_corpus: str
    continuing_corpus: str
    difference: str


class SipHealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    portfolio_id: str
    as_of: str
    summary: SipHealthSummarySchema
    sips: list[SipHealthItemSchema]
    what_if: SipStopWhatIfSchema | None = None


# --- 2. Benchmark Comparison ---


class BenchmarkFundSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheme_code: int
    name: str
    amc: str | None


class BenchmarkFlagsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    benchmark_insufficient_units: bool
    benchmark_history_starts_late: bool
    nav_gap_days: int
    nav_gap_count: int


class BenchmarkComparisonResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    portfolio_id: str
    benchmark: BenchmarkFundSchema
    as_of: str
    benchmark_value: str
    portfolio_value: str
    difference: str
    benchmark_xirr: XirrResultSchema
    portfolio_xirr: XirrResultSchema
    xirr_difference: str | None
    benchmark_units: str
    terminal_nav: str | None
    terminal_nav_date: str | None
    flags: BenchmarkFlagsSchema


# --- 3. Fund Costs & Cost Drag ---


class UpsertFundCostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expense_ratio_pct: Decimal = Field(
        ...,
        description="User-entered Total Expense Ratio percent (0.00 to 5.00, up to 2 decimals).",
    )


class FundCostItemSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheme_code: int
    fund_name: str
    asset_class: str
    expense_ratio_pct: str
    updated_at: str


class FundCostListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[FundCostItemSchema]
    note: str


class DeleteFundCostResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheme_code: int
    deleted: bool


class CostDragFundRowSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheme_code: int
    fund_name: str
    asset_class: str
    position_value: str
    expense_ratio_pct: str | None
    annual_cost_inr: str | None
    projected_drag_inr: str | None
    has_ter: bool


class MissingTerFundSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheme_code: int
    fund_name: str
    asset_class: str
    position_value: str


class PortfolioCostDragResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    portfolio_id: str
    years: int = COST_DRAG_DEFAULT_YEARS
    gross_return_pct: str = str(COST_DRAG_DEFAULT_RETURN_PCT)
    total_portfolio_value: str
    covered_value: str
    weighted_avg_ter_pct: str | None
    total_annual_cost_inr: str
    total_projected_drag_inr: str
    funds: list[CostDragFundRowSchema]
    missing_ter_funds: list[MissingTerFundSchema]
    note: str


# --- 4. Monte Carlo Goal Probability ---


class ProbabilityAssumptionsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    annual_return_pct: Decimal
    annual_vol_pct: Decimal


class ProbabilityMixInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    equity_pct: Decimal


class GoalProbabilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paths: int = MC_PATHS
    seed: int | None = None
    assumptions: ProbabilityAssumptionsInput | None = None
    mix: ProbabilityMixInput | None = None


class GoalProbabilityPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_amount: Decimal
    target_date: date
    manual_current_value: Decimal = Decimal("0.00")
    manual_monthly_sip: Decimal = Decimal("0.00")
    portfolio_ids: list[str] = Field(default_factory=list)
    sip_ids: list[str] = Field(default_factory=list)
    paths: int = MC_PATHS
    seed: int | None = None
    assumptions: ProbabilityAssumptionsInput | None = None
    mix: ProbabilityMixInput | None = None


class ProbabilityAssumptionsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    annual_return_pct: str
    annual_vol_pct: str
    source: str
    equity_pct: str | None = None
    note: str


class GoalProbabilityResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal_id: str | None = None
    goal_name: str | None = None
    target_amount: str
    target_date: str
    months: int
    current_value: str
    monthly_sip: str
    probability_pct: str
    p10: str
    p50: str
    p90: str
    mean: str
    deterministic_projected_value: str
    paths: int
    seed: int
    assumptions: ProbabilityAssumptionsSchema
    note: str
