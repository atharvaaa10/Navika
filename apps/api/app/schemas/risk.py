"""Pydantic schemas for 4-factor risk scoring at portfolio and cross-portfolio scopes."""

from typing import Any

from pydantic import BaseModel, ConfigDict


class RiskFactorDetailSchema(BaseModel):
    """Breakdown of an individual risk factor."""

    model_config = ConfigDict(from_attributes=True)

    key: str
    score: str
    max: int
    detail: dict[str, Any]
    explanation: str


class LargestHoldingSchema(BaseModel):
    """Details of the largest single fund."""

    model_config = ConfigDict(from_attributes=True)

    scheme_code: int
    name: str
    share_pct: str


class RiskFlagsSchema(BaseModel):
    """Risk scoring estimation and quality flags."""

    model_config = ConfigDict(from_attributes=True)

    fallback_positions: int
    stale_positions: int
    hybrid_equity_estimated: bool


class RiskResponse(BaseModel):
    """Result of 4-factor risk scoring."""

    scope: str
    portfolio_id: str | None = None
    as_of: str | None
    score: int | None
    label: str | None
    reason: str | None
    total_value: str
    factors: list[RiskFactorDetailSchema]
    largest_holding: LargestHoldingSchema | None
    flags: RiskFlagsSchema
    methodology_version: int
    methodology_note: str
    disclaimer: str


class PortfolioRiskSummaryItemSchema(BaseModel):
    """Individual portfolio summary within cross-portfolio risk response."""

    portfolio_id: str
    portfolio_name: str
    score: int | None
    label: str | None
    reason: str | None
    total_value: str


class RiskSummaryResponse(BaseModel):
    """Overall cross-portfolio risk score and per-portfolio breakdown."""

    overall: RiskResponse
    portfolios: list[PortfolioRiskSummaryItemSchema]
    as_of: str | None
