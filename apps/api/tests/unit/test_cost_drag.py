"""Unit and property tests for pure expense-ratio cost drag engine."""

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.cost_drag import (
    CostDragPositionInput,
    compute_cost_drag,
    compute_portfolio_cost_drag,
)


def test_cost_drag_hand_computed_examples() -> None:
    """Hand check: V=100000, g=10%, t=1%: N=1 -> 1000.00; N=2 -> 2190.00."""
    assert compute_cost_drag(Decimal("100000.00"), Decimal("1.00"), Decimal("10.00"), 1) == Decimal(
        "1000.00"
    )
    assert compute_cost_drag(Decimal("100000.00"), Decimal("1.00"), Decimal("10.00"), 2) == Decimal(
        "2190.00"
    )


def test_cost_drag_zero_and_missing_ters() -> None:
    """Verify TER=0 yields 0 drag and portfolio aggregation excludes missing TERs cleanly."""
    res = compute_portfolio_cost_drag(
        [
            CostDragPositionInput(
                scheme_code=122639,
                fund_name="PPFC",
                asset_class="equity",
                current_value=Decimal("100000.00"),
                expense_ratio_pct=Decimal("0.60"),
            ),
            CostDragPositionInput(
                scheme_code=120716,
                fund_name="Nifty Index",
                asset_class="equity",
                current_value=Decimal("50000.00"),
                expense_ratio_pct=None,
            ),
            CostDragPositionInput(
                scheme_code=120503,
                fund_name="Zero Fee",
                asset_class="debt",
                current_value=Decimal("25000.00"),
                expense_ratio_pct=Decimal("0.00"),
            ),
        ],
        gross_return_pct=Decimal("10.00"),
        years=1,
    )
    assert res.total_portfolio_value == Decimal("175000.00")
    assert res.covered_value == Decimal("125000.00")
    assert res.weighted_avg_ter_pct == Decimal("0.48")
    assert res.total_annual_cost_inr == Decimal("600.00")
    assert res.total_projected_drag_inr == Decimal("600.00")
    assert len(res.missing_ter_funds) == 1
    assert res.missing_ter_funds[0]["scheme_code"] == 120716


def test_cost_drag_validation_bounds() -> None:
    """TER outside 0..5 or years outside 1..40 raises ValueError."""
    with pytest.raises(ValueError):
        compute_cost_drag(Decimal("10000"), Decimal("5.01"), Decimal("10"), 10)
    with pytest.raises(ValueError):
        compute_cost_drag(Decimal("10000"), Decimal("1.00"), Decimal("10"), 41)


@given(
    val=st.decimals(min_value=Decimal("0"), max_value=Decimal("10000000"), places=2),
    ter=st.decimals(min_value=Decimal("0"), max_value=Decimal("5"), places=2),
    years=st.integers(min_value=1, max_value=30),
)
@settings(max_examples=40)
def test_cost_drag_properties(val: Decimal, ter: Decimal, years: int) -> None:
    """Cost drag is always non-negative and zero iff value or ter is zero."""
    drag = compute_cost_drag(val, ter, Decimal("12.00"), years)
    assert drag >= Decimal("0.00")
    if ter == Decimal("0.00") or val == Decimal("0.00"):
        assert drag == Decimal("0.00")
    elif ter >= Decimal("0.10") and val >= Decimal("1000.00"):
        assert drag > Decimal("0.00")
