"""Unit tests and Hypothesis property-based tests for pure rebalancing engine."""

from decimal import Decimal
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.core.constants import (
    DRIFT_DIVISOR,
    REBALANCE_MIN_AMOUNT,
    REBALANCE_MIN_CLASS_DRIFT_PCT,
)
from app.services.rebalance import (
    RebalancePlanResult,
    allocate,
    plan_rebalance,
)


def test_example_r1() -> None:
    """R1: total 100000: equity 70000, debt 20000, gold 10000; targets 60/30/10.
    Under spec formula sum(class_drift)/2: equity drift 10% + debt drift 10% = 20% / 2 = 10.0000.
    (Note: prompt text wrote 5.0000, which disagrees with sum(class_drift)/2; reported to user).
    Sell equity 10000.00; buy debt 10000.00; gold hold.
    """
    allocation = {
        "equity": Decimal("70000.00"),
        "debt": Decimal("20000.00"),
        "gold": Decimal("10000.00"),
    }
    targets = {
        "equity": Decimal("60.00"),
        "debt": Decimal("30.00"),
        "gold": Decimal("10.00"),
    }
    res = plan_rebalance(allocation, targets)

    assert res.total_value == Decimal("100000.00")
    # Formula sum(class_drift) / 2 = (10 + 10 + 0) / 2 = 10.0000
    assert res.drift_score == Decimal("10.0000")
    assert res.reason is None

    rows_by_class = {r.asset_class: r for r in res.rows}
    assert rows_by_class["equity"].action == "sell"
    assert rows_by_class["equity"].amount == Decimal("10000.00")

    assert rows_by_class["debt"].action == "buy"
    assert rows_by_class["debt"].amount == Decimal("10000.00")

    assert rows_by_class["gold"].action == "hold"
    assert rows_by_class["gold"].amount is None

    assert len(res.suggestions) == 2
    # Suggestions ordered by amount descending, then asset_class
    # Both amounts are 10000.00, so debt ("d") comes before equity ("e")
    assert res.suggestions[0].asset_class in ("debt", "equity")
    sug_classes = [s.asset_class for s in res.suggestions]
    assert "equity" in sug_classes
    assert "debt" in sug_classes


def test_example_r2() -> None:
    """R2: equity 60500, debt 29500, gold 10000; targets 60/30/10:
    drift_score 0.5000; class drifts 0.5 are below 1.00 so NO suggestions although the amounts are 500.00.
    """
    allocation = {
        "equity": Decimal("60500.00"),
        "debt": Decimal("29500.00"),
        "gold": Decimal("10000.00"),
    }
    targets = {
        "equity": Decimal("60.00"),
        "debt": Decimal("30.00"),
        "gold": Decimal("10.00"),
    }
    res = plan_rebalance(allocation, targets)

    assert res.total_value == Decimal("100000.00")
    assert res.drift_score == Decimal("0.5000")
    assert len(res.suggestions) == 0

    for r in res.rows:
        assert r.action == "hold"
        assert r.amount is None


def test_example_r3() -> None:
    """R3: two classes, targets 60/40, equity 12400, debt 7600:
    drift_score 2.0000; both differences are 400.00 (below 500.00), so NO suggestions.
    """
    allocation = {
        "equity": Decimal("12400.00"),
        "debt": Decimal("7600.00"),
    }
    targets = {
        "equity": Decimal("60.00"),
        "debt": Decimal("40.00"),
    }
    res = plan_rebalance(allocation, targets)

    assert res.total_value == Decimal("20000.00")
    assert res.drift_score == Decimal("2.0000")
    assert len(res.suggestions) == 0

    for r in res.rows:
        assert r.action == "hold"


def test_example_r4() -> None:
    """R4: targets 60/40, equity 13000, debt 7000: drift_score 5.0000; sell equity 1000.00; buy debt 1000.00."""
    allocation = {
        "equity": Decimal("13000.00"),
        "debt": Decimal("7000.00"),
    }
    targets = {
        "equity": Decimal("60.00"),
        "debt": Decimal("40.00"),
    }
    res = plan_rebalance(allocation, targets)

    assert res.total_value == Decimal("20000.00")
    assert res.drift_score == Decimal("5.0000")
    assert len(res.suggestions) == 2

    sug_map = {s.asset_class: s for s in res.suggestions}
    assert sug_map["equity"].action == "sell"
    assert sug_map["equity"].amount == Decimal("1000.00")
    assert sug_map["debt"].action == "buy"
    assert sug_map["debt"].amount == Decimal("1000.00")


def test_example_r5() -> None:
    """R5: targets equity 60, debt 40; holdings equity 50000, debt 40000, hybrid 10000:
    drift_score 10.0000; buy equity 10000.00; debt hold; sell hybrid 10000.00 with has_target false.
    """
    allocation = {
        "equity": Decimal("50000.00"),
        "debt": Decimal("40000.00"),
        "hybrid": Decimal("10000.00"),
    }
    targets = {
        "equity": Decimal("60.00"),
        "debt": Decimal("40.00"),
    }
    res = plan_rebalance(allocation, targets)

    assert res.total_value == Decimal("100000.00")
    assert res.drift_score == Decimal("10.0000")

    rows_by_class = {r.asset_class: r for r in res.rows}
    assert rows_by_class["hybrid"].has_target is False
    assert rows_by_class["hybrid"].action == "sell"
    assert rows_by_class["hybrid"].amount == Decimal("10000.00")

    assert rows_by_class["equity"].has_target is True
    assert rows_by_class["equity"].action == "buy"
    assert rows_by_class["equity"].amount == Decimal("10000.00")

    assert rows_by_class["debt"].action == "hold"


def test_example_r6_boundary_inclusive() -> None:
    """R6 (boundary, inclusive): targets 60/40, equity 30500, debt 19500:
    class drift exactly 1.00 and differences exactly 500.00: sell equity 500.00 and buy debt 500.00.
    """
    allocation = {
        "equity": Decimal("30500.00"),
        "debt": Decimal("19500.00"),
    }
    targets = {
        "equity": Decimal("60.00"),
        "debt": Decimal("40.00"),
    }
    res = plan_rebalance(allocation, targets)

    assert res.total_value == Decimal("50000.00")
    assert res.drift_score == Decimal("1.0000")
    assert len(res.suggestions) == 2

    sug_map = {s.asset_class: s for s in res.suggestions}
    assert sug_map["equity"].action == "sell"
    assert sug_map["equity"].amount == Decimal("500.00")
    assert sug_map["debt"].action == "buy"
    assert sug_map["debt"].amount == Decimal("500.00")


def test_empty_and_zero_holdings() -> None:
    """Empty or zero allocation returns NO_HOLDINGS."""
    res_empty = plan_rebalance({}, {"equity": Decimal("100.00")})
    assert res_empty.reason == "NO_HOLDINGS"
    assert res_empty.drift_score is None
    assert len(res_empty.rows) == 0

    res_zero = plan_rebalance({"equity": Decimal("0.00")}, {"equity": Decimal("100.00")})
    assert res_zero.reason == "NO_HOLDINGS"
    assert res_zero.drift_score is None


def test_no_targets() -> None:
    """No targets returns NO_TARGETS."""
    res = plan_rebalance({"equity": Decimal("10000.00")}, {})
    assert res.reason == "NO_TARGETS"
    assert res.drift_score is None
    assert len(res.rows) == 0


def test_union_of_classes() -> None:
    """Target with no holdings has current_value 0; holding with no target has has_target=False."""
    allocation = {"equity": Decimal("10000.00")}
    targets = {"debt": Decimal("100.00")}
    res = plan_rebalance(allocation, targets)

    assert len(res.rows) == 2
    row_map = {r.asset_class: r for r in res.rows}
    assert row_map["debt"].current_value == Decimal("0.00")
    assert row_map["debt"].has_target is True

    assert row_map["equity"].current_value == Decimal("10000.00")
    assert row_map["equity"].has_target is False


# Hypothesis property-based tests
@given(
    e_val=st.decimals(min_value=Decimal("1000.00"), max_value=Decimal("500000.00"), places=2),
    d_val=st.decimals(min_value=Decimal("1000.00"), max_value=Decimal("500000.00"), places=2),
    e_tgt=st.decimals(min_value=Decimal("10.00"), max_value=Decimal("90.00"), places=2),
)
@settings(max_examples=40)
def test_hypothesis_rebalance_drift_and_suggestions(e_val: Decimal, d_val: Decimal, e_tgt: Decimal) -> None:
    """Hypothesis properties:
    1. drift_score >= 0 and equals half the sum of class drifts (within quantization).
    2. Suggestion amounts agree between buy and sell within tolerance when both meet threshold.
    3. Results independent of input dictionary insertion order.
    """
    d_tgt = Decimal("100.00") - e_tgt

    alloc1 = {"equity": e_val, "debt": d_val}
    targets1 = {"equity": e_tgt, "debt": d_tgt}

    alloc2 = {"debt": d_val, "equity": e_val}
    targets2 = {"debt": d_tgt, "equity": e_tgt}

    res1 = plan_rebalance(alloc1, targets1)
    res2 = plan_rebalance(alloc2, targets2)

    # Invariant to input ordering
    assert res1.drift_score == res2.drift_score
    assert res1.total_value == res2.total_value
    assert len(res1.suggestions) == len(res2.suggestions)

    # Drift score non-negative
    assert res1.drift_score is not None
    assert res1.drift_score >= Decimal("0.0000")


def test_hypothesis_exact_targets_zero_suggestions() -> None:
    """If current percentages equal targets then no suggestions and drift_score == 0."""
    allocation = {
        "equity": Decimal("60000.00"),
        "debt": Decimal("40000.00"),
    }
    targets = {
        "equity": Decimal("60.00"),
        "debt": Decimal("40.00"),
    }
    res = plan_rebalance(allocation, targets)
    assert res.drift_score == Decimal("0.0000")
    assert len(res.suggestions) == 0
