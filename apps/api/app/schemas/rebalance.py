"""Pydantic schemas for portfolio rebalancing and historical runs."""

from typing import Any

from pydantic import BaseModel, ConfigDict


class RebalanceRowSchema(BaseModel):
    """Asset class comparison row."""

    model_config = ConfigDict(from_attributes=True)

    asset_class: str
    has_target: bool
    current_value: str
    current_pct: str
    target_pct: str
    target_value: str
    difference: str
    class_drift: str
    action: str  # buy, sell, hold
    amount: str | None = None


class RebalanceSuggestionSchema(BaseModel):
    """Threshold-filtered rebalancing recommendation."""

    model_config = ConfigDict(from_attributes=True)

    asset_class: str
    action: str  # buy, sell
    amount: str
    reason: str


class RebalanceThresholdsSchema(BaseModel):
    """Active thresholds applied during suggestion evaluation."""

    min_amount: str
    min_class_drift_pct: str


class RebalanceFlagsSchema(BaseModel):
    """Data quality and valuation flags."""

    fallback_positions: int
    stale_positions: int


class RebalanceResponse(BaseModel):
    """Full rebalance calculation result."""

    portfolio_id: str
    as_of: str | None
    total_value: str
    drift_score: str | None
    reason: str | None
    thresholds: RebalanceThresholdsSchema
    rows: list[RebalanceRowSchema]
    suggestions: list[RebalanceSuggestionSchema]
    flags: RebalanceFlagsSchema
    methodology_version: int
    disclaimer: str


class RebalanceRunSummarySchema(BaseModel):
    """Summary of saved historical rebalance run."""

    id: str
    portfolio_id: str
    created_at: str
    as_of: str | None
    total_value: str
    drift_score: str
    suggestions_count: int
    methodology_version: int


class RebalanceRunDetailResponse(BaseModel):
    """Detailed saved historical rebalance run including full snapshot."""

    id: str
    portfolio_id: str
    created_at: str
    as_of: str | None
    total_value: str
    drift_score: str
    suggestions_count: int
    methodology_version: int
    snapshot: dict[str, Any]


class RebalanceRunsListResponse(BaseModel):
    """Paginated list of saved rebalance runs."""

    items: list[RebalanceRunSummarySchema]
    has_more: bool
