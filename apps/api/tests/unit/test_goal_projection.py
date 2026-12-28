"""Unit tests and Hypothesis property-based tests for pure goal projection engine."""

from datetime import date
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.goal_projection import (
    derive_goal_status,
    months_remaining,
    project,
)
from app.services.goal_scenarios import project_scenario


def test_scenario_baseline_agrees_with_existing_goal_projection() -> None:
    result = project_scenario(
        current_value=Decimal("100000"),
        monthly_sip=Decimal("10000"),
        target_amount=Decimal("250000"),
        months=12,
        annual_return_pct=Decimal(12),
        inflation_pct=Decimal(0),
    )
    assert result.projected_value == Decimal("240775.78")
    assert result.shortfall == Decimal("9224.22")
    assert result.new_contributions == Decimal("120000.00")


def test_scenario_increases_sip_on_the_thirteenth_deposit_at_zero_return() -> None:
    result = project_scenario(
        current_value=Decimal(100),
        monthly_sip=Decimal(10),
        target_amount=Decimal(300),
        months=13,
        annual_return_pct=Decimal(0),
        inflation_pct=Decimal(0),
        step_up_pct=Decimal(10),
        lump_sum=Decimal(25),
    )
    assert result.new_contributions == Decimal("156.00")
    assert result.projected_value == Decimal("256.00")
    assert result.shortfall == Decimal("44.00")


def test_scenario_adjusts_target_and_purchasing_power_separately() -> None:
    result = project_scenario(
        current_value=Decimal(1210),
        monthly_sip=Decimal(0),
        target_amount=Decimal(1000),
        months=24,
        annual_return_pct=Decimal(0),
        inflation_pct=Decimal(10),
    )
    assert result.projected_value == result.target_at_date == Decimal("1210.00")
    assert result.value_in_todays_rupees == Decimal("1000.00")
    assert result.shortfall == result.surplus == Decimal("0.00")


def test_example_g1() -> None:
    """G1: current 100000, SIP 10000, n = 12: projected_value 240775.78; target 250000 gives
    shortfall 9224.22, required_sip 10720.12, additional_monthly_needed 720.12, progress_pct 40.00, status off_track.
    """
    res = project(
        current_value=Decimal("100000.00"),
        monthly_sip=Decimal("10000.00"),
        target_amount=Decimal("250000.00"),
        months=12,
    )

    assert res.projected_value == Decimal("240775.78")
    assert res.shortfall == Decimal("9224.22")
    assert res.required_sip == Decimal("10720.12")
    assert res.additional_monthly_needed == Decimal("720.12")
    assert res.progress_pct == Decimal("40.00")

    today = date(2026, 11, 24)
    target_date = date(2027, 11, 24)
    status = derive_goal_status(
        current_value=Decimal("100000.00"),
        projected_value=res.projected_value,
        target_amount=Decimal("250000.00"),
        today=today,
        target_date=target_date,
    )
    assert status == "off_track"


def test_example_g2() -> None:
    """G2: current 100000, SIP 20000, n = 12, target 250000: projected_value 368869.06, shortfall 0.00,
    status on_track, required_sip 10720.12, additional_monthly_needed 0.00.
    """
    res = project(
        current_value=Decimal("100000.00"),
        monthly_sip=Decimal("20000.00"),
        target_amount=Decimal("250000.00"),
        months=12,
    )

    assert res.projected_value == Decimal("368869.06")
    assert res.shortfall == Decimal("0.00")
    assert res.required_sip == Decimal("10720.12")
    assert res.additional_monthly_needed == Decimal("0.00")

    today = date(2026, 11, 24)
    target_date = date(2027, 11, 24)
    status = derive_goal_status(
        current_value=Decimal("100000.00"),
        projected_value=res.projected_value,
        target_amount=Decimal("250000.00"),
        today=today,
        target_date=target_date,
    )
    assert status == "on_track"


def test_example_g3() -> None:
    """G3: n = 1: current 0, SIP 10000 gives 10100.00; current 100000, SIP 0 gives 101000.00.
    Months with today = 2026-11-24:
    target 2027-11-24 gives 12; 2027-11-23 gives 11; 2027-11-30 gives 12;
    2026-12-24 gives 1; 2026-12-23 gives 0.
    current >= target gives status achieved with required_sip 0.00.
    Multiplier for n = 12: 12.809328043328869 (to 15 digits).
    """
    # n = 1 cases
    res_sip_only = project(
        current_value=Decimal("0.00"),
        monthly_sip=Decimal("10000.00"),
        target_amount=Decimal("100000.00"),
        months=1,
    )
    assert res_sip_only.projected_value == Decimal("10100.00")

    res_current_only = project(
        current_value=Decimal("100000.00"),
        monthly_sip=Decimal("0.00"),
        target_amount=Decimal("200000.00"),
        months=1,
    )
    assert res_current_only.projected_value == Decimal("101000.00")

    # Months arithmetic
    today = date(2026, 11, 24)
    assert months_remaining(today, date(2027, 11, 24)) == 12
    assert months_remaining(today, date(2027, 11, 23)) == 11
    assert months_remaining(today, date(2027, 11, 30)) == 12
    assert months_remaining(today, date(2026, 12, 24)) == 1
    assert months_remaining(today, date(2026, 12, 23)) == 0

    # n = 0 edge cases: required_sip null when target not reached, 0.00 when reached
    res_zero_months = project(
        current_value=Decimal("50000.00"),
        monthly_sip=Decimal("5000.00"),
        target_amount=Decimal("100000.00"),
        months=0,
    )
    assert res_zero_months.projected_value == Decimal("50000.00")
    assert res_zero_months.required_sip is None
    assert res_zero_months.additional_monthly_needed is None

    # Achieved status with current >= target
    status_achieved = derive_goal_status(
        current_value=Decimal("150000.00"),
        projected_value=Decimal("150000.00"),
        target_amount=Decimal("100000.00"),
        today=today,
        target_date=date(2025, 1, 1),  # even if past due, achieved takes precedence
    )
    assert status_achieved == "achieved"

    # Multiplier precision for n = 12: Decimal gives 12.8093280433289... (float gives 12.809328043328869)
    r = Decimal("0.01")
    one_plus_r_12 = (Decimal("1") + r) ** 12
    multiplier = ((one_plus_r_12 - Decimal("1")) / r) * (Decimal("1") + r)
    expected_multiplier_prefix = "12.809328043328"
    assert str(multiplier).startswith(expected_multiplier_prefix)


def test_status_precedence() -> None:
    """Verify derivation precedence: achieved > past_due > on_track > off_track."""
    today = date(2026, 11, 24)

    # 1. Achieved: current >= target
    assert (
        derive_goal_status(
            current_value=Decimal("100000.00"),
            projected_value=Decimal("100000.00"),
            target_amount=Decimal("100000.00"),
            today=today,
            target_date=date(2025, 1, 1),
        )
        == "achieved"
    )

    # 2. Past due: target_date <= today and current < target
    assert (
        derive_goal_status(
            current_value=Decimal("80000.00"),
            projected_value=Decimal("80000.00"),
            target_amount=Decimal("100000.00"),
            today=today,
            target_date=date(2026, 11, 24),
        )
        == "past_due"
    )

    # 3. On track: target_date > today and projected >= target
    assert (
        derive_goal_status(
            current_value=Decimal("50000.00"),
            projected_value=Decimal("120000.00"),
            target_amount=Decimal("100000.00"),
            today=today,
            target_date=date(2027, 11, 24),
        )
        == "on_track"
    )

    # 4. Off track: target_date > today and projected < target
    assert (
        derive_goal_status(
            current_value=Decimal("50000.00"),
            projected_value=Decimal("90000.00"),
            target_amount=Decimal("100000.00"),
            today=today,
            target_date=date(2027, 11, 24),
        )
        == "off_track"
    )


def test_period_start_vs_end_mutation_detection() -> None:
    """Period start multiplier includes factor (1+r). When period_start is False, the result differs."""
    res_start = project(
        current_value=Decimal("0.00"),
        monthly_sip=Decimal("10000.00"),
        target_amount=Decimal("200000.00"),
        months=12,
        sip_at_period_start=True,
    )
    res_end = project(
        current_value=Decimal("0.00"),
        monthly_sip=Decimal("10000.00"),
        target_amount=Decimal("200000.00"),
        months=12,
        sip_at_period_start=False,
    )
    # Start: 10000 * 12.809328 = 128093.28
    # End: 10000 * 12.682503 = 126825.03
    assert res_start.projected_value != res_end.projected_value
    assert res_start.projected_value > res_end.projected_value


# Hypothesis property tests
@given(
    c1=st.decimals(min_value=Decimal("0.00"), max_value=Decimal("100000.00"), places=2),
    c2=st.decimals(min_value=Decimal("100001.00"), max_value=Decimal("200000.00"), places=2),
    sip=st.decimals(min_value=Decimal("1000.00"), max_value=Decimal("50000.00"), places=2),
    months=st.integers(min_value=1, max_value=60),
)
@settings(max_examples=40)
def test_hypothesis_monotonicity_in_current_value(
    c1: Decimal, c2: Decimal, sip: Decimal, months: int
) -> None:
    """Hypothesis: Projected value is strictly non-decreasing with respect to current value."""
    res1 = project(c1, sip, Decimal("500000.00"), months)
    res2 = project(c2, sip, Decimal("500000.00"), months)
    assert res2.projected_value >= res1.projected_value


@given(
    current=st.decimals(min_value=Decimal("10000.00"), max_value=Decimal("100000.00"), places=2),
    sip1=st.decimals(min_value=Decimal("1000.00"), max_value=Decimal("20000.00"), places=2),
    sip2=st.decimals(min_value=Decimal("20001.00"), max_value=Decimal("40000.00"), places=2),
    months=st.integers(min_value=1, max_value=60),
)
@settings(max_examples=40)
def test_hypothesis_monotonicity_in_sip(
    current: Decimal, sip1: Decimal, sip2: Decimal, months: int
) -> None:
    """Hypothesis: Projected value is strictly non-decreasing with respect to monthly SIP."""
    res1 = project(current, sip1, Decimal("500000.00"), months)
    res2 = project(current, sip2, Decimal("500000.00"), months)
    assert res2.projected_value >= res1.projected_value


def test_progress_zero_when_current_zero() -> None:
    """Progress pct is exactly 0.00 when current_value is 0."""
    res = project(Decimal("0.00"), Decimal("1000.00"), Decimal("50000.00"), 12)
    assert res.progress_pct == Decimal("0.00")
