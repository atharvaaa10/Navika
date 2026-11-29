"""Unit and property tests for pure Monte Carlo goal probability engine."""

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.goal_projection import project
from app.services.monte_carlo import (
    MonteCarloAssumptions,
    derive_default_assumptions,
    simulate_goal_probability,
)


def test_monte_carlo_zero_vol_matches_deterministic_projection() -> None:
    """Hand check: vol=0, initial=100000, sip=10000, 12m, 12% -> 240775.78 == project()."""
    assumptions = MonteCarloAssumptions(
        annual_return_pct=Decimal("12.00"),
        annual_vol_pct=Decimal("0.00"),
        source="user_override",
    )
    res = simulate_goal_probability(
        current_value=Decimal("100000.00"),
        monthly_sip=Decimal("10000.00"),
        target_amount=Decimal("240775.78"),
        months=12,
        assumptions=assumptions,
        paths=100,
        seed=42,
    )
    det = project(
        current_value=Decimal("100000.00"),
        monthly_sip=Decimal("10000.00"),
        target_amount=Decimal("240775.78"),
        months=12,
    )
    assert res.p10 == res.p50 == res.p90 == res.mean == Decimal("240775.78")
    assert res.deterministic_projected_value == det.projected_value == Decimal("240775.78")
    assert res.probability_pct == Decimal("100.00")


def test_monte_carlo_seed_determinism_and_assumptions() -> None:
    """Verify weighted assumption derivation, user mix fallback, and fixed-seed reproducibility."""
    weighted = derive_default_assumptions({"equity": Decimal("60000"), "debt": Decimal("40000")})
    assert weighted.source == "portfolio_weighted"
    assert weighted.annual_return_pct == Decimal("10.00")
    assert weighted.annual_vol_pct == Decimal("10.80")

    fallback = derive_default_assumptions({})
    assert fallback.source == "user_mix"
    assert fallback.equity_pct == Decimal("60.00")
    assert fallback.annual_return_pct == Decimal("10.00")
    assert fallback.annual_vol_pct == Decimal("10.80")

    r1 = simulate_goal_probability(
        current_value=Decimal("100000"),
        monthly_sip=Decimal("5000"),
        target_amount=Decimal("200000"),
        months=12,
        assumptions=fallback,
        paths=500,
        seed=123,
    )
    r2 = simulate_goal_probability(
        current_value=Decimal("100000"),
        monthly_sip=Decimal("5000"),
        target_amount=Decimal("200000"),
        months=12,
        assumptions=fallback,
        paths=500,
        seed=123,
    )
    assert r1 == r2
    assert r1.p10 <= r1.p50 <= r1.p90


def test_monte_carlo_work_cap() -> None:
    """Verify paths * months cap and max paths raise ValueError."""
    assumptions = derive_default_assumptions({})
    with pytest.raises(ValueError):
        simulate_goal_probability(
            current_value=Decimal("1000"),
            monthly_sip=Decimal("100"),
            target_amount=Decimal("5000"),
            months=500,
            assumptions=assumptions,
            paths=5000,
        )


@given(
    target_low=st.decimals(min_value=Decimal("10000"), max_value=Decimal("200000"), places=2),
    extra_target=st.decimals(min_value=Decimal("1000"), max_value=Decimal("300000"), places=2),
    ret_low=st.decimals(min_value=Decimal("4.00"), max_value=Decimal("10.00"), places=2),
    extra_ret=st.decimals(min_value=Decimal("1.00"), max_value=Decimal("8.00"), places=2),
)
@settings(max_examples=25)
def test_monte_carlo_monotonicity(
    target_low: Decimal, extra_target: Decimal, ret_low: Decimal, extra_ret: Decimal
) -> None:
    """Probability stays in [0, 100], p10 <= p50 <= p90, decreasing in target, increasing in return."""
    a_low = MonteCarloAssumptions(
        annual_return_pct=ret_low, annual_vol_pct=Decimal("15.00"), source="user_override"
    )
    a_high = MonteCarloAssumptions(
        annual_return_pct=ret_low + extra_ret,
        annual_vol_pct=Decimal("15.00"),
        source="user_override",
    )
    base = simulate_goal_probability(
        current_value=Decimal("100000"),
        monthly_sip=Decimal("5000"),
        target_amount=target_low,
        months=12,
        assumptions=a_low,
        paths=200,
        seed=99,
    )
    higher_target = simulate_goal_probability(
        current_value=Decimal("100000"),
        monthly_sip=Decimal("5000"),
        target_amount=target_low + extra_target,
        months=12,
        assumptions=a_low,
        paths=200,
        seed=99,
    )
    higher_return = simulate_goal_probability(
        current_value=Decimal("100000"),
        monthly_sip=Decimal("5000"),
        target_amount=target_low,
        months=12,
        assumptions=a_high,
        paths=200,
        seed=99,
    )
    assert Decimal("0.00") <= base.probability_pct <= Decimal("100.00")
    assert base.p10 <= base.p50 <= base.p90
    assert higher_target.probability_pct <= base.probability_pct
    assert higher_return.probability_pct >= base.probability_pct
