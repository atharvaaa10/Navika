"""Pure SIP health, adherence, streak, and stop-contributing what-if engine."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from app.core.constants import SIP_AT_RISK_PENDING_DAYS, SIP_PENDING_GRACE_DAYS
from app.services.sip_schedule import (
    PauseInterval,
    derive_status,
    is_date_in_pauses,
    iter_due_dates,
    next_due_date,
)

AMOUNT_QUANT = Decimal("0.01")
UNITS_QUANT = Decimal("0.0001")
PERCENT_QUANT = Decimal("0.01")


@dataclass(frozen=True)
class SipInstallmentHealthInput:
    """Plain installment record needed for pure SIP health evaluation."""

    due_date: date
    status: str  # "executed" | "skipped" | "pending"
    executed_amount: Decimal = Decimal("0.00")
    executed_units: Decimal = Decimal("0.0000")


@dataclass(frozen=True)
class SipHealthInput:
    """Plain SIP specification and installment ledger for pure health calculation."""

    sip_id: UUID
    scheme_code: int
    fund_name: str
    amount: Decimal
    day_of_month: int
    start_date: date
    end_date: date | None
    step_up_percent: Decimal
    pauses: list[PauseInterval]
    installments: list[SipInstallmentHealthInput]


@dataclass(frozen=True)
class SipHealthItem:
    """Derived health metrics and label for a single SIP."""

    sip_id: UUID
    scheme_code: int
    fund_name: str
    status: str
    health_label: str  # "healthy" | "attention" | "at_risk"
    expected_installments: int
    executed: int
    skipped: int
    pending_delayed: int
    missed: int
    adherence_pct: Decimal | None
    current_streak: int
    total_invested: Decimal
    units_acquired: Decimal
    next_due_date: date | None


@dataclass(frozen=True)
class SipHealthSummary:
    """Portfolio-wide SIP health summary counters and overall adherence."""

    total_sips: int
    healthy_count: int
    attention_count: int
    at_risk_count: int
    expected_installments: int
    executed: int
    skipped: int
    pending_delayed: int
    missed: int
    overall_adherence_pct: Decimal | None


@dataclass(frozen=True)
class SipStopWhatIfResult:
    """Comparison of stopping SIP contributions early vs continuing through horizon."""

    monthly_amount: Decimal
    months_total: int
    stop_after_months: int
    annual_return_pct: Decimal
    stopped_corpus: Decimal
    continuing_corpus: Decimal
    difference: Decimal


def evaluate_single_sip_health(sip: SipHealthInput, today_ist: date) -> SipHealthItem:
    """Compute adherence, streak, missed counts, and health label for one SIP."""
    sip_status = derive_status(sip.start_date, sip.end_date, sip.pauses, today_ist)
    next_due = next_due_date(sip.start_date, sip.day_of_month, sip.end_date, sip.pauses, today_ist)

    expected_dates = iter_due_dates(
        start_date=sip.start_date,
        day_of_month=sip.day_of_month,
        end_date=sip.end_date,
        pauses=sip.pauses,
        until=today_ist,
    )
    expected_count = len(expected_dates)

    by_due_date: dict[date, SipInstallmentHealthInput] = {
        inst.due_date: inst
        for inst in sip.installments
        if not is_date_in_pauses(inst.due_date, sip.pauses)
    }

    executed = 0
    skipped = 0
    pending_delayed = 0
    max_delay_days = 0
    total_invested = Decimal("0.00")
    units_acquired = Decimal("0.0000")

    for due_d in expected_dates:
        inst = by_due_date.get(due_d)
        if inst is None:
            continue
        st = inst.status.lower()
        if st == "executed":
            executed += 1
            total_invested += inst.executed_amount
            units_acquired += inst.executed_units
        elif st == "skipped":
            skipped += 1
        elif st == "pending":
            age_days = (today_ist - due_d).days
            if age_days > SIP_PENDING_GRACE_DAYS:
                pending_delayed += 1
                if age_days > max_delay_days:
                    max_delay_days = age_days

    missed = skipped + pending_delayed
    if expected_count > 0:
        adherence_pct: Decimal | None = (
            (Decimal(executed) * Decimal("100")) / Decimal(expected_count)
        ).quantize(PERCENT_QUANT, rounding=ROUND_HALF_UP)
    else:
        adherence_pct = None

    # Current streak: consecutive executed installments counting back from the latest due date
    current_streak = 0
    for due_d in reversed(expected_dates):
        inst = by_due_date.get(due_d)
        if inst is not None and inst.status.lower() == "executed":
            current_streak += 1
        else:
            break

    if max_delay_days > SIP_AT_RISK_PENDING_DAYS or (
        adherence_pct is not None and adherence_pct < Decimal("70.00")
    ):
        health_label = "at_risk"
    elif adherence_pct is None or (adherence_pct >= Decimal("90.00") and pending_delayed == 0):
        health_label = "healthy"
    else:
        health_label = "attention"

    return SipHealthItem(
        sip_id=sip.sip_id,
        scheme_code=sip.scheme_code,
        fund_name=sip.fund_name,
        status=sip_status,
        health_label=health_label,
        expected_installments=expected_count,
        executed=executed,
        skipped=skipped,
        pending_delayed=pending_delayed,
        missed=missed,
        adherence_pct=adherence_pct,
        current_streak=current_streak,
        total_invested=total_invested.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP),
        units_acquired=units_acquired.quantize(UNITS_QUANT, rounding=ROUND_HALF_UP),
        next_due_date=next_due,
    )


def evaluate_portfolio_sip_health(
    sips: Sequence[SipHealthInput],
    today_ist: date,
) -> tuple[SipHealthSummary, list[SipHealthItem]]:
    """Evaluate all SIPs of a portfolio and aggregate summary label counts and adherence."""
    items = [evaluate_single_sip_health(s, today_ist) for s in sips]

    healthy_count = sum(1 for it in items if it.health_label == "healthy")
    attention_count = sum(1 for it in items if it.health_label == "attention")
    at_risk_count = sum(1 for it in items if it.health_label == "at_risk")

    expected_sum = sum(it.expected_installments for it in items)
    executed_sum = sum(it.executed for it in items)
    skipped_sum = sum(it.skipped for it in items)
    pending_delayed_sum = sum(it.pending_delayed for it in items)
    missed_sum = skipped_sum + pending_delayed_sum

    overall_adherence = (
        ((Decimal(executed_sum) * Decimal("100")) / Decimal(expected_sum)).quantize(
            PERCENT_QUANT, rounding=ROUND_HALF_UP
        )
        if expected_sum > 0
        else None
    )

    summary = SipHealthSummary(
        total_sips=len(items),
        healthy_count=healthy_count,
        attention_count=attention_count,
        at_risk_count=at_risk_count,
        expected_installments=expected_sum,
        executed=executed_sum,
        skipped=skipped_sum,
        pending_delayed=pending_delayed_sum,
        missed=missed_sum,
        overall_adherence_pct=overall_adherence,
    )
    return summary, items


def what_if_stop(
    monthly_amount: Decimal,
    months_total: int,
    stop_after_months: int,
    annual_return_pct: Decimal,
) -> SipStopWhatIfResult:
    """Compare projected corpus if SIP stops after stop_after_months vs continuing for months_total.

    Contributions occur at the START of each month, compounding at monthly rate = annual/12/100.
    """
    if months_total < 0:
        raise ValueError("months_total must be >= 0")
    if stop_after_months < 0 or stop_after_months > months_total:
        raise ValueError("stop_after_months must be between 0 and months_total")

    monthly_rate = annual_return_pct / Decimal("12") / Decimal("100")
    growth_factor = Decimal("1") + monthly_rate

    def _simulate(active_months: int) -> Decimal:
        balance = Decimal("0")
        for month in range(1, months_total + 1):
            contrib = monthly_amount if month <= active_months else Decimal("0")
            balance = (balance + contrib) * growth_factor
        return balance.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)

    stopped_corpus = _simulate(stop_after_months)
    continuing_corpus = _simulate(months_total)
    difference = max(
        Decimal("0.00"),
        (continuing_corpus - stopped_corpus).quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP),
    )

    return SipStopWhatIfResult(
        monthly_amount=monthly_amount.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP),
        months_total=months_total,
        stop_after_months=stop_after_months,
        annual_return_pct=annual_return_pct.quantize(PERCENT_QUANT, rounding=ROUND_HALF_UP),
        stopped_corpus=stopped_corpus,
        continuing_corpus=continuing_corpus,
        difference=difference,
    )
