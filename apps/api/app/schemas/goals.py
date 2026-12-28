"""Pydantic schemas for goals, projections, and linked portfolio/SIP associations."""

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import GOAL_ANNUAL_RETURN_PCT, GOAL_MAX_AMOUNT

GoalScenarioKind = Literal["current", "annual_step_up", "lump_sum", "alternate_date"]


class GoalScenarioRequest(BaseModel):
    """Shared assumptions and optional changes to compare on one saved goal."""

    annual_return_pct: Decimal = Field(
        default=GOAL_ANNUAL_RETURN_PCT, ge=-30, le=30, decimal_places=2
    )
    inflation_pct: Decimal = Field(default=Decimal(0), ge=0, le=20, decimal_places=2)
    annual_sip_step_up_pct: Decimal = Field(default=Decimal(0), ge=0, le=30, decimal_places=2)
    lump_sum: Decimal = Field(default=Decimal(0), ge=0, le=GOAL_MAX_AMOUNT, decimal_places=2)
    alternate_target_date: date | None = None


class GoalScenarioCase(BaseModel):
    kind: GoalScenarioKind
    target_date: date
    months: int
    annual_sip_step_up_pct: str
    lump_sum: str
    projected_value: str
    target_at_date: str
    value_in_todays_rupees: str
    shortfall: str
    surplus: str
    new_contributions: str


class GoalScenarioResponse(BaseModel):
    as_of: date
    current_value: str
    monthly_sip: str
    annual_return_pct: str
    inflation_pct: str
    cases: list[GoalScenarioCase]


class CreateGoalRequest(BaseModel):
    """Payload for creating a new financial goal."""

    name: str = Field(min_length=1, max_length=100)
    target_amount: Decimal = Field(gt=0)
    target_date: date
    manual_current_value: Decimal = Field(default=Decimal("0.00"), ge=0)
    manual_monthly_sip: Decimal = Field(default=Decimal("0.00"), ge=0)
    portfolio_ids: list[UUID] | None = None
    sip_ids: list[UUID] | None = None


class PatchGoalRequest(BaseModel):
    """Payload for modifying an existing goal."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    target_amount: Decimal | None = Field(default=None, gt=0)
    target_date: date | None = None
    manual_current_value: Decimal | None = Field(default=None, ge=0)
    manual_monthly_sip: Decimal | None = Field(default=None, ge=0)
    portfolio_ids: list[UUID] | None = None
    sip_ids: list[UUID] | None = None


class GoalInputsSchema(BaseModel):
    """Component values feeding into the goal projection."""

    manual_current_value: str
    linked_portfolios_value: str
    current_value: str
    manual_monthly_sip: str
    linked_sips_monthly: str
    monthly_sip: str


class GoalProjectionSchema(BaseModel):
    """Mathematical projection outputs for a goal."""

    assumed_annual_return_pct: str
    projected_value: str
    shortfall: str
    required_sip: str | None
    additional_monthly_needed: str | None
    progress_pct: str


class LinkedPortfolioSchema(BaseModel):
    """Brief representation of a linked portfolio."""

    id: str
    name: str
    current_value: str


class LinkedSipSchema(BaseModel):
    """Brief representation of a linked SIP."""

    id: str
    fund_name: str
    status: str
    monthly_amount_used: str


class GoalFlagsSchema(BaseModel):
    """Status flags for goal data quality and sharing."""

    fallback_positions: int
    stale_positions: int
    shares_portfolios: bool
    has_step_up_sips: bool


class GoalResponse(BaseModel):
    """Full financial goal detail and real-time projection."""

    model_config = ConfigDict(from_attributes=True)

    id: str | None = None
    name: str
    target_amount: str
    target_date: str
    months_remaining: int
    status: str
    inputs: GoalInputsSchema
    projection: GoalProjectionSchema
    linked_portfolios: list[LinkedPortfolioSchema]
    linked_sips: list[LinkedSipSchema]
    flags: GoalFlagsSchema
    as_of: str
    disclaimer: str
    created_at: str | None = None
