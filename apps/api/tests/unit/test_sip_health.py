"""Unit and property tests for pure SIP health, adherence, streak, and what-if engine."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import uuid4

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.sip_health import (
    SipHealthInput,
    SipInstallmentHealthInput,
    evaluate_portfolio_sip_health,
    evaluate_single_sip_health,
    what_if_stop,
)


@dataclass
class _Pause:
    paused_from: date
    resumed_on: date | None = None


def test_sip_health_labels_and_streaks() -> None:
    """Verify healthy (>=90, no pending_delayed), attention (>=70), and at_risk (<70 or >30d pending)."""
    today = date(2026, 4, 15)

    # 1. Healthy: 4 executed, 1 recent pending within grace (7 days: 2026-04-10)
    sip_healthy = SipHealthInput(
        sip_id=uuid4(),
        scheme_code=122639,
        fund_name="PPFC",
        amount=Decimal("5000.00"),
        day_of_month=10,
        start_date=date(2025, 12, 10),
        end_date=None,
        step_up_percent=Decimal("0.00"),
        pauses=[],
        installments=[
            SipInstallmentHealthInput(
                date(2025, 12, 10), "executed", Decimal("5000.00"), Decimal("100.0000")
            ),
            SipInstallmentHealthInput(
                date(2026, 1, 10), "executed", Decimal("5000.00"), Decimal("100.0000")
            ),
            SipInstallmentHealthInput(
                date(2026, 2, 10), "executed", Decimal("5000.00"), Decimal("100.0000")
            ),
            SipInstallmentHealthInput(
                date(2026, 3, 10), "executed", Decimal("5000.00"), Decimal("100.0000")
            ),
            SipInstallmentHealthInput(date(2026, 4, 10), "pending"),  # 5 days old <= 7 grace
        ],
    )
    h1 = evaluate_single_sip_health(sip_healthy, today)
    assert h1.expected_installments == 5
    assert h1.executed == 4
    assert h1.pending_delayed == 0
    assert h1.adherence_pct == Decimal("80.00")  # <90 due to unexecuted within grace
    assert h1.health_label == "attention"

    # Exactly 100% executed without pending_delayed -> healthy, streak 4
    sip_perfect = SipHealthInput(
        sip_id=uuid4(),
        scheme_code=122639,
        fund_name="PPFC Perfect",
        amount=Decimal("5000.00"),
        day_of_month=5,
        start_date=date(2026, 1, 5),
        end_date=None,
        step_up_percent=Decimal("0.00"),
        pauses=[],
        installments=[
            SipInstallmentHealthInput(
                date(2026, 1, 5), "executed", Decimal("5000.00"), Decimal("100.0000")
            ),
            SipInstallmentHealthInput(
                date(2026, 2, 5), "executed", Decimal("5000.00"), Decimal("100.0000")
            ),
            SipInstallmentHealthInput(
                date(2026, 3, 5), "executed", Decimal("5000.00"), Decimal("100.0000")
            ),
            SipInstallmentHealthInput(
                date(2026, 4, 5), "executed", Decimal("5000.00"), Decimal("100.0000")
            ),
        ],
    )
    h2 = evaluate_single_sip_health(sip_perfect, today)
    assert h2.health_label == "healthy"
    assert h2.adherence_pct == Decimal("100.00")
    assert h2.current_streak == 4
    assert h2.total_invested == Decimal("20000.00")
    assert h2.units_acquired == Decimal("400.0000")

    # Old pending (> 30 days) even with >=90% adherence -> at_risk
    sip_old_pending = SipHealthInput(
        sip_id=uuid4(),
        scheme_code=122639,
        fund_name="PPFC Old Pending",
        amount=Decimal("1000.00"),
        day_of_month=5,
        start_date=date(2026, 1, 5),
        end_date=None,
        step_up_percent=Decimal("0.00"),
        pauses=[],
        installments=[
            SipInstallmentHealthInput(date(2026, 1, 5), "pending"),  # >30 days before 2026-04-15
            SipInstallmentHealthInput(
                date(2026, 2, 5), "executed", Decimal("1000.00"), Decimal("10.0000")
            ),
            SipInstallmentHealthInput(
                date(2026, 3, 5), "executed", Decimal("1000.00"), Decimal("10.0000")
            ),
            SipInstallmentHealthInput(
                date(2026, 4, 5), "executed", Decimal("1000.00"), Decimal("10.0000")
            ),
        ],
    )
    h3 = evaluate_single_sip_health(sip_old_pending, today)
    assert h3.pending_delayed == 1
    assert h3.health_label == "at_risk"
    assert h3.current_streak == 3

    summary, items = evaluate_portfolio_sip_health(
        [sip_healthy, sip_perfect, sip_old_pending], today
    )
    assert summary.total_sips == 3
    assert summary.healthy_count == 1
    assert summary.attention_count == 1
    assert summary.at_risk_count == 1
    assert len(items) == 3


def test_sip_health_future_or_paused_expected_zero() -> None:
    """When all scheduled due dates are paused or in the future, adherence_pct is None."""
    today = date(2026, 4, 15)
    sip_future = SipHealthInput(
        sip_id=uuid4(),
        scheme_code=122639,
        fund_name="Future SIP",
        amount=Decimal("2000.00"),
        day_of_month=20,
        start_date=date(2026, 4, 20),
        end_date=None,
        step_up_percent=Decimal("0.00"),
        pauses=[],
        installments=[],
    )
    res_future = evaluate_single_sip_health(sip_future, today)
    assert res_future.expected_installments == 0
    assert res_future.adherence_pct is None
    assert res_future.health_label == "healthy"
    assert res_future.next_due_date == date(2026, 4, 20)

    sip_paused = SipHealthInput(
        sip_id=uuid4(),
        scheme_code=122639,
        fund_name="Paused SIP",
        amount=Decimal("2000.00"),
        day_of_month=5,
        start_date=date(2026, 1, 5),
        end_date=None,
        step_up_percent=Decimal("0.00"),
        pauses=[_Pause(paused_from=date(2026, 1, 1), resumed_on=date(2026, 5, 1))],
        installments=[],
    )
    res_paused = evaluate_single_sip_health(sip_paused, today)
    assert res_paused.expected_installments == 0
    assert res_paused.adherence_pct is None


def test_what_if_stop_hand_computed() -> None:
    """Hand check: 10000 monthly, 12 months, 12% -> continuing 128093.28, stop 0 -> 0.00."""
    res_zero = what_if_stop(
        monthly_amount=Decimal("10000.00"),
        months_total=12,
        stop_after_months=0,
        annual_return_pct=Decimal("12.00"),
    )
    assert res_zero.stopped_corpus == Decimal("0.00")
    assert res_zero.continuing_corpus == Decimal("128093.28")
    assert res_zero.difference == Decimal("128093.28")

    res_full = what_if_stop(
        monthly_amount=Decimal("10000.00"),
        months_total=12,
        stop_after_months=12,
        annual_return_pct=Decimal("12.00"),
    )
    assert res_full.stopped_corpus == res_full.continuing_corpus == Decimal("128093.28")
    assert res_full.difference == Decimal("0.00")

    res_mid = what_if_stop(
        monthly_amount=Decimal("10000.00"),
        months_total=12,
        stop_after_months=6,
        annual_return_pct=Decimal("12.00"),
    )
    assert Decimal("0.00") < res_mid.stopped_corpus < res_mid.continuing_corpus
    assert res_mid.difference == res_mid.continuing_corpus - res_mid.stopped_corpus


@given(
    executed_flags=st.lists(st.booleans(), min_size=1, max_size=24),
    stop_after=st.integers(min_value=0, max_value=24),
)
@settings(max_examples=40)
def test_sip_health_properties(executed_flags: list[bool], stop_after: int) -> None:
    """Adherence stays in [0, 100] and what-if stopped corpus never exceeds continuing corpus."""
    months = len(executed_flags)
    s_after = min(stop_after, months)
    wi = what_if_stop(
        monthly_amount=Decimal("2500.00"),
        months_total=months,
        stop_after_months=s_after,
        annual_return_pct=Decimal("10.00"),
    )
    assert wi.stopped_corpus <= wi.continuing_corpus
    assert wi.difference >= Decimal("0.00")

    # Check adherence invariant across random install states
    today = date(2026, 4, 15)
    start = date(2024, 1, 5)
    installments = []
    y, m = start.year, start.month
    for flag in executed_flags:
        d = date(y, m, 5)
        if d > today:
            break
        installments.append(
            SipInstallmentHealthInput(
                due_date=d,
                status="executed" if flag else "skipped",
                executed_amount=Decimal("1000.00") if flag else Decimal("0.00"),
                executed_units=Decimal("10.0000") if flag else Decimal("0.0000"),
            )
        )
        m += 1
        if m > 12:
            m = 1
            y += 1
    if installments:
        last_d = installments[-1].due_date
        sip = SipHealthInput(
            sip_id=uuid4(),
            scheme_code=122639,
            fund_name="Prop SIP",
            amount=Decimal("1000.00"),
            day_of_month=5,
            start_date=start,
            end_date=last_d,
            step_up_percent=Decimal("0.00"),
            pauses=[],
            installments=installments,
        )
        res = evaluate_single_sip_health(sip, today)
        if res.adherence_pct is not None:
            assert Decimal("0.00") <= res.adherence_pct <= Decimal("100.00")
