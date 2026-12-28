"""Pure goal future-value projection and status derivation engine.

Compounding with fixed annual return (12%) and monthly rate r = 1% (0.01).
Contributions occur at period start (or period end if configured).
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from app.core.constants import GOAL_ANNUAL_RETURN_PCT, GOAL_SIP_AT_PERIOD_START


class GoalProjectionResult(NamedTuple):
    """Result of pure future value projection."""

    assumed_annual_return_pct: Decimal
    projected_value: Decimal
    shortfall: Decimal
    required_sip: Decimal | None
    additional_monthly_needed: Decimal | None
    progress_pct: Decimal


def months_remaining(today: date, target_date: date) -> int:
    """Compute whole calendar months remaining from today to target_date.

    Formula: (ty - y)*12 + (tm - m) - (1 if td < d else 0), minimum 0.
    """
    raw_months = (target_date.year - today.year) * 12 + (target_date.month - today.month)
    if target_date.day < today.day:
        raw_months -= 1
    return max(0, raw_months)


def contribution_factors(
    monthly_rate: Decimal, months: int, sip_at_period_start: bool = GOAL_SIP_AT_PERIOD_START
) -> tuple[Decimal, Decimal]:
    """Growth of a starting balance and future value of one unit contributed monthly."""
    growth = (1 + monthly_rate) ** months
    multiplier = (growth - 1) / monthly_rate if monthly_rate else Decimal(months)
    if sip_at_period_start:
        multiplier *= 1 + monthly_rate
    return growth, multiplier


def project(
    current_value: Decimal,
    monthly_sip: Decimal,
    target_amount: Decimal,
    months: int,
    sip_at_period_start: bool = GOAL_SIP_AT_PERIOD_START,
) -> GoalProjectionResult:
    """Project future value of current holdings and monthly SIP contributions.

    Math:
    r = 0.01 (1% per month)
    fv_current = current_value * (1+r)^n
    multiplier = ((1+r)^n - 1) / r * (1+r) if period_start else ((1+r)^n - 1) / r
    fv_sip = monthly_sip * multiplier
    projected_value = fv_current + fv_sip (quantized 0.01)
    shortfall = max(target - projected_value, 0)
    required_sip = (target - fv_current) / multiplier when target > fv_current else 0.00
    additional_monthly_needed = max(required_sip - monthly_sip, 0)
    When n = 0: multiplier = 0, projected_value = current_value, required_sip is null if target not reached.
    progress_pct = current_value / target * 100 (not capped).
    """
    r = GOAL_ANNUAL_RETURN_PCT / Decimal("12") / Decimal("100")  # 0.01 exactly

    if months == 0:
        multiplier = Decimal("0")
        projected_value = current_value.quantize(Decimal("0.01"), ROUND_HALF_UP)
        shortfall = max(Decimal("0.00"), target_amount - projected_value)
        if current_value >= target_amount:
            required_sip: Decimal | None = Decimal("0.00")
            additional_needed: Decimal | None = Decimal("0.00")
        else:
            required_sip = None
            additional_needed = None
    else:
        growth, multiplier = contribution_factors(r, months, sip_at_period_start)
        fv_current = current_value * growth
        fv_sip = monthly_sip * multiplier
        projected_value = (fv_current + fv_sip).quantize(Decimal("0.01"), ROUND_HALF_UP)
        shortfall = max(Decimal("0.00"), target_amount - projected_value)

        if target_amount > fv_current:
            required_sip = ((target_amount - fv_current) / multiplier).quantize(
                Decimal("0.01"), ROUND_HALF_UP
            )
        else:
            required_sip = Decimal("0.00")

        additional_needed = max(Decimal("0.00"), required_sip - monthly_sip)

    if target_amount > Decimal("0.00"):
        progress_pct = ((current_value / target_amount) * Decimal("100")).quantize(
            Decimal("0.01"), ROUND_HALF_UP
        )
    else:
        progress_pct = Decimal("0.00")

    return GoalProjectionResult(
        assumed_annual_return_pct=GOAL_ANNUAL_RETURN_PCT,
        projected_value=projected_value,
        shortfall=shortfall,
        required_sip=required_sip,
        additional_monthly_needed=additional_needed,
        progress_pct=progress_pct,
    )


def derive_goal_status(
    current_value: Decimal,
    projected_value: Decimal,
    target_amount: Decimal,
    today: date,
    target_date: date,
) -> str:
    """Derive real-time goal progress status.

    Precedence:
    1. 'achieved' when current_value >= target_amount
    2. 'past_due' when target_date <= today
    3. 'on_track' when projected_value >= target_amount
    4. 'off_track'
    """
    if current_value >= target_amount:
        return "achieved"
    if target_date <= today:
        return "past_due"
    if projected_value >= target_amount:
        return "on_track"
    return "off_track"
