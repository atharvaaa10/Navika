"""Deterministic what-if projections for goal funding and purchasing power."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.services.goal_projection import contribution_factors

_PAISE = Decimal("0.01")
_MONTHS_PER_YEAR = 12


@dataclass(frozen=True)
class GoalScenarioResult:
    projected_value: Decimal
    target_at_date: Decimal
    value_in_todays_rupees: Decimal
    shortfall: Decimal
    surplus: Decimal
    new_contributions: Decimal


def project_scenario(
    *,
    current_value: Decimal,
    monthly_sip: Decimal,
    target_amount: Decimal,
    months: int,
    annual_return_pct: Decimal,
    inflation_pct: Decimal,
    step_up_pct: Decimal = Decimal(0),
    lump_sum: Decimal = Decimal(0),
) -> GoalScenarioResult:
    """Apply a lump sum today, then optionally raise monthly SIP after each 12 deposits."""
    with localcontext() as context:
        context.prec = 50
        monthly_rate = annual_return_pct / 100 / _MONTHS_PER_YEAR
        balance = current_value + lump_sum
        total_paid = lump_sum
        contribution = monthly_sip
        block_size = _MONTHS_PER_YEAR if step_up_pct else max(months, 1)
        for start in range(0, months, block_size):
            count = min(block_size, months - start)
            growth, multiplier = contribution_factors(monthly_rate, count)
            balance = balance * growth + contribution * multiplier
            total_paid += contribution * count
            if step_up_pct:
                contribution = (contribution * (1 + step_up_pct / 100)).quantize(
                    _PAISE, ROUND_HALF_UP
                )

        inflation_factor = (1 + inflation_pct / 100) ** (Decimal(months) / _MONTHS_PER_YEAR)
        projected = balance.quantize(_PAISE, ROUND_HALF_UP)
        target = (target_amount * inflation_factor).quantize(_PAISE, ROUND_HALF_UP)
        return GoalScenarioResult(
            projected_value=projected,
            target_at_date=target,
            value_in_todays_rupees=(balance / inflation_factor).quantize(_PAISE, ROUND_HALF_UP),
            shortfall=max(Decimal("0.00"), target - projected),
            surplus=max(Decimal("0.00"), projected - target),
            new_contributions=total_paid.quantize(_PAISE, ROUND_HALF_UP),
        )
