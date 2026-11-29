"""Unit and Hypothesis property tests for pure Phase 11 alert state machine."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.alert_eval import (
    evaluate_drift_above,
    evaluate_goal_off_track,
    evaluate_sip_delayed,
)
from app.services.alert_state import OpenEventState, transition_alert_state


def _day(n: int) -> datetime:
    return datetime(2026, 1, 1, 10, 0, tzinfo=UTC) + timedelta(days=n)


def test_drift_above_hand_timeline() -> None:
    """Replay hand timeline for DRIFT_ABOVE threshold 5.00 once daily (days 0..11)."""
    threshold = Decimal("5.00")
    timeline = [
        (0, Decimal("4.00"), "noop", False),
        (1, Decimal("6.00"), "open", True),
        (2, Decimal("6.50"), "noop", False),
        (8, Decimal("6.20"), "renotify", True),
        (9, Decimal("4.80"), "noop", False),
        (10, Decimal("4.40"), "resolve", False),
        (11, Decimal("5.10"), "open", True),
    ]

    open_ev: OpenEventState | None = None
    for day_num, drift, exp_action, exp_notify in timeline:
        now = _day(day_num)
        ev_res = evaluate_drift_above(
            portfolio_name="Retirement",
            threshold_pct=threshold,
            drift_score=drift,
            rebalance_reason=None,
            has_open_event=open_ev is not None,
        )
        tr = transition_alert_state(open_event=open_ev, breached=ev_res.breached, now_utc=now)
        assert tr.action == exp_action, f"Day {day_num}: expected {exp_action}, got {tr.action}"
        assert tr.should_notify is exp_notify, f"Day {day_num}: notify mismatch"

        if tr.action == "open":
            open_ev = OpenEventState(opened_at=now, last_notified_at=now)
        elif tr.action == "renotify" and open_ev is not None:
            open_ev = OpenEventState(opened_at=open_ev.opened_at, last_notified_at=now)
        elif tr.action == "resolve":
            open_ev = None


def test_goal_hand_timeline() -> None:
    """Replay Goal timeline: on_track -> off_track -> off_track -> on_track -> past_due."""
    steps = [
        (0, "on_track", "noop", False),
        (1, "off_track", "open", True),
        (2, "off_track", "noop", False),
        (3, "on_track", "resolve", False),
        (4, "past_due", "open", True),
    ]
    open_ev: OpenEventState | None = None
    for day_num, status, exp_action, exp_notify in steps:
        now = _day(day_num)
        ev_res = evaluate_goal_off_track(goal_name="House", goal_status=status)
        tr = transition_alert_state(open_event=open_ev, breached=ev_res.breached, now_utc=now)
        assert tr.action == exp_action
        assert tr.should_notify is exp_notify
        if tr.action == "open":
            open_ev = OpenEventState(opened_at=now, last_notified_at=now)
        elif tr.action == "resolve":
            open_ev = None


def test_sip_hand_timeline_and_skip_noop() -> None:
    """Replay SIP timeline: 0 -> 2 -> 2 -> 0, plus skipped evaluation invariant."""
    steps = [
        (0, 0, "noop", False),
        (1, 2, "open", True),
        (2, 2, "noop", False),
        (3, 0, "resolve", False),
    ]
    open_ev: OpenEventState | None = None
    for day_num, delayed, exp_action, exp_notify in steps:
        now = _day(day_num)
        ev_res = evaluate_sip_delayed(portfolio_name="SIP Port", pending_delayed_total=delayed)
        tr = transition_alert_state(open_event=open_ev, breached=ev_res.breached, now_utc=now)
        assert tr.action == exp_action
        assert tr.should_notify is exp_notify
        if tr.action == "open":
            open_ev = OpenEventState(opened_at=now, last_notified_at=now)
        elif tr.action == "resolve":
            open_ev = None

    # Skipped evaluation preserves existing open event without notifying or resolving
    open_ev = OpenEventState(opened_at=_day(1), last_notified_at=_day(1))
    tr_skip = transition_alert_state(open_event=open_ev, breached=None, now_utc=_day(10))
    assert tr_skip.action == "skip"
    assert tr_skip.should_notify is False


@given(
    breach_seq=st.lists(st.one_of(st.none(), st.booleans()), min_size=1, max_size=40),
    day_deltas=st.lists(st.integers(min_value=1, max_value=5), min_size=40, max_size=40),
)
@settings(max_examples=50)
def test_alert_state_machine_invariants(
    breach_seq: list[bool | None], day_deltas: list[int]
) -> None:
    """Invariants: <=1 open event, cooldown >=7d between notifies, resolved rule always re-opens."""
    open_events: list[OpenEventState] = []
    last_notify_time: datetime | None = None
    now = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)

    for idx, breached in enumerate(breach_seq):
        now = now + timedelta(days=day_deltas[idx % len(day_deltas)])
        curr = open_events[0] if open_events else None
        was_resolved_before = curr is None

        tr = transition_alert_state(open_event=curr, breached=breached, now_utc=now)

        if tr.action == "open":
            assert was_resolved_before
            assert tr.should_notify is True
            open_events.append(OpenEventState(opened_at=now, last_notified_at=now))
        elif tr.action == "renotify":
            assert curr is not None
            assert tr.should_notify is True
            assert (now - curr.last_notified_at) >= timedelta(days=7)
            open_events[0] = OpenEventState(opened_at=curr.opened_at, last_notified_at=now)
        elif tr.action == "resolve":
            assert curr is not None
            assert tr.should_notify is False
            open_events.clear()
        elif tr.action in ("noop", "skip"):
            assert tr.should_notify is False

        # Never more than 1 open event
        assert len(open_events) <= 1

        # Notifications respect cooldown (reset when newly opened after resolution)
        if tr.should_notify:
            if not was_resolved_before and last_notify_time is not None:
                assert (now - last_notify_time) >= timedelta(days=7)
            last_notify_time = now
        if tr.action == "resolve":
            last_notify_time = None
        if was_resolved_before and breached is True:
            assert tr.action == "open"
