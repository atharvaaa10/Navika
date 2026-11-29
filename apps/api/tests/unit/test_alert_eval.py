"""Unit tests for pure Phase 11 alert rule evaluators."""

from decimal import Decimal

from app.services.alert_eval import (
    evaluate_drift_above,
    evaluate_goal_off_track,
    evaluate_sip_delayed,
)


def test_drift_above_boundaries_hysteresis_and_skip() -> None:
    """Verify threshold exact hit, 0.50 hysteresis band when open, and NO_TARGETS/NO_HOLDINGS skip."""
    # Exact threshold when closed -> breach
    r_exact = evaluate_drift_above(
        portfolio_name="Core",
        threshold_pct=Decimal("5.00"),
        drift_score=Decimal("5.0000"),
        rebalance_reason=None,
        has_open_event=False,
    )
    assert r_exact.breached is True
    assert r_exact.severity == "warning"

    # Below threshold when closed -> not breached
    r_below = evaluate_drift_above(
        portfolio_name="Core",
        threshold_pct=Decimal("5.00"),
        drift_score=Decimal("4.8000"),
        rebalance_reason=None,
        has_open_event=False,
    )
    assert r_below.breached is False

    # Exactly threshold - 0.50 (4.50) while open -> still open (>= 4.50)
    r_hyst_keep = evaluate_drift_above(
        portfolio_name="Core",
        threshold_pct=Decimal("5.00"),
        drift_score=Decimal("4.5000"),
        rebalance_reason=None,
        has_open_event=True,
    )
    assert r_hyst_keep.breached is True

    # Below threshold - 0.50 (4.4999) while open -> cleared
    r_hyst_clear = evaluate_drift_above(
        portfolio_name="Core",
        threshold_pct=Decimal("5.00"),
        drift_score=Decimal("4.4999"),
        rebalance_reason=None,
        has_open_event=True,
    )
    assert r_hyst_clear.breached is False

    # Skipped reasons -> breached=None
    for reason in ("NO_TARGETS", "NO_HOLDINGS"):
        r_skip = evaluate_drift_above(
            portfolio_name="Empty",
            threshold_pct=Decimal("5.00"),
            drift_score=None,
            rebalance_reason=reason,
            has_open_event=True,
        )
        assert r_skip.breached is None


def test_sip_delayed_evaluator() -> None:
    """Verify pending_delayed > 0 triggers and 0 clears."""
    assert (
        evaluate_sip_delayed(
            portfolio_name="SIP Port", pending_delayed_total=0, delayed_sips_count=0
        ).breached
        is False
    )
    res = evaluate_sip_delayed(
        portfolio_name="SIP Port", pending_delayed_total=2, delayed_sips_count=1
    )
    assert res.breached is True
    assert res.severity == "warning"
    assert res.last_value == "2"


def test_goal_off_track_evaluator() -> None:
    """Verify off_track/past_due breach and on_track/achieved clear."""
    assert evaluate_goal_off_track(goal_name="House", goal_status="on_track").breached is False
    assert evaluate_goal_off_track(goal_name="House", goal_status="achieved").breached is False
    assert evaluate_goal_off_track(goal_name="House", goal_status="off_track").breached is True
    assert evaluate_goal_off_track(goal_name="House", goal_status="past_due").breached is True
