"""Pure benchmark comparison engine replaying portfolio cash flows against benchmark NAVs."""

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.services.xirr import CashFlow, XirrResult, solve_xirr

AMOUNT_QUANT = Decimal("0.01")
RATE_DIFF_QUANT = Decimal("0.000001")


@dataclass(frozen=True)
class BenchmarkTxnInput:
    """Minimal chronological transaction record for benchmark replay."""

    txn_date: date
    txn_type: str  # "buy" | "sell" | "dividend_reinvest"
    amount: Decimal


@dataclass(frozen=True)
class BenchmarkNavPoint:
    """Single historical benchmark NAV point."""

    nav_date: date
    nav: Decimal


@dataclass(frozen=True)
class BenchmarkFlags:
    """Diagnostic quality flags surfaced by benchmark replay."""

    benchmark_insufficient_units: bool
    benchmark_history_starts_late: bool
    nav_gap_days: int
    nav_gap_count: int


@dataclass(frozen=True)
class BenchmarkComparisonResult:
    """Result comparing actual portfolio outcome to hypothetical benchmark investing."""

    benchmark_value: Decimal
    portfolio_value: Decimal
    difference: Decimal
    benchmark_xirr: XirrResult
    portfolio_xirr: XirrResult
    xirr_difference: str | None
    benchmark_units: Decimal
    terminal_nav: Decimal | None
    terminal_nav_date: date | None
    flags: BenchmarkFlags


def compute_benchmark_comparison(
    txns: Sequence[BenchmarkTxnInput],
    benchmark_nav_points: Sequence[BenchmarkNavPoint],
    portfolio_value: Decimal,
    portfolio_xirr: XirrResult,
    terminal_date: date,
) -> BenchmarkComparisonResult:
    """Replay portfolio external cash flows against benchmark NAV history.

    - Ignores dividend_reinvest transactions (consistent with Phase 5 XIRR).
    - Buys acquire amount / NAV(d); sells liquidate amount / NAV(d), clamped at 0 units.
    - NAV(d) uses the first benchmark NAV on or after d (falling back to latest NAV <= terminal_date
      if transaction is later than the final benchmark point), counting any date gaps.
    """
    relevant_txns = sorted(
        (
            t
            for t in txns
            if t.txn_date <= terminal_date and t.txn_type.lower() in ("buy", "sell", "dividend")
        ),
        key=lambda t: (t.txn_date, 0 if t.txn_type.lower() == "buy" else 1),
    )

    sorted_navs = sorted(
        (
            pt
            for pt in benchmark_nav_points
            if pt.nav_date <= terminal_date and pt.nav > Decimal("0")
        ),
        key=lambda pt: pt.nav_date,
    )

    if not relevant_txns:
        zero = Decimal("0.00")
        p_val = portfolio_value.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)
        empty_xirr = solve_xirr([], has_open_positions=False, has_live_nav=bool(sorted_navs))
        term_pt = sorted_navs[-1] if sorted_navs else None
        return BenchmarkComparisonResult(
            benchmark_value=zero,
            portfolio_value=p_val,
            difference=(p_val - zero).quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP),
            benchmark_xirr=empty_xirr,
            portfolio_xirr=portfolio_xirr,
            xirr_difference=None,
            benchmark_units=Decimal("0"),
            terminal_nav=term_pt.nav if term_pt else None,
            terminal_nav_date=term_pt.nav_date if term_pt else None,
            flags=BenchmarkFlags(
                benchmark_insufficient_units=False,
                benchmark_history_starts_late=False,
                nav_gap_days=0,
                nav_gap_count=0,
            ),
        )

    if not sorted_navs:
        p_val = portfolio_value.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)
        no_nav_xirr = solve_xirr(
            [
                CashFlow(t.txn_date, -t.amount if t.txn_type.lower() == "buy" else t.amount)
                for t in relevant_txns
            ],
            has_open_positions=True,
            has_live_nav=False,
        )
        return BenchmarkComparisonResult(
            benchmark_value=Decimal("0.00"),
            portfolio_value=p_val,
            difference=p_val,
            benchmark_xirr=no_nav_xirr,
            portfolio_xirr=portfolio_xirr,
            xirr_difference=None,
            benchmark_units=Decimal("0"),
            terminal_nav=None,
            terminal_nav_date=None,
            flags=BenchmarkFlags(
                benchmark_insufficient_units=False,
                benchmark_history_starts_late=True,
                nav_gap_days=0,
                nav_gap_count=0,
            ),
        )

    nav_dates = [pt.nav_date for pt in sorted_navs]
    history_starts_late = sorted_navs[0].nav_date > relevant_txns[0].txn_date

    # Terminal benchmark NAV = latest NAV on or before terminal_date
    term_idx = bisect_right(nav_dates, terminal_date) - 1
    term_pt = sorted_navs[term_idx]

    units = Decimal("0")
    insufficient_units = False
    nav_gap_days = 0
    nav_gap_count = 0
    flows: list[CashFlow] = []
    has_sell = False

    for txn in relevant_txns:
        t_type = txn.txn_type.lower()
        idx = bisect_left(nav_dates, txn.txn_date)
        nav_pt = sorted_navs[idx] if idx < len(sorted_navs) else term_pt

        if nav_pt.nav_date != txn.txn_date:
            nav_gap_count += 1
            nav_gap_days += abs((nav_pt.nav_date - txn.txn_date).days)

        if t_type == "buy":
            units += txn.amount / nav_pt.nav
            flows.append(CashFlow(flow_date=txn.txn_date, amount=-txn.amount))
        elif t_type == "sell":
            has_sell = True
            sell_units = txn.amount / nav_pt.nav
            if sell_units > units:
                insufficient_units = True
                actual_outflow = (units * nav_pt.nav).quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)
                units = Decimal("0")
                if actual_outflow > Decimal("0.00"):
                    flows.append(CashFlow(flow_date=txn.txn_date, amount=actual_outflow))
            else:
                units -= sell_units
                flows.append(CashFlow(flow_date=txn.txn_date, amount=txn.amount))
        elif t_type == "dividend":
            flows.append(CashFlow(flow_date=txn.txn_date, amount=txn.amount))

    benchmark_value = (units * term_pt.nav).quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)
    if benchmark_value > Decimal("0.00"):
        effective_term_date = max(term_pt.nav_date, relevant_txns[-1].txn_date)
        flows.append(CashFlow(flow_date=effective_term_date, amount=benchmark_value))

    bench_xirr = solve_xirr(
        flows,
        has_open_positions=units > Decimal("0"),
        has_live_nav=True,
        closed_flows_present=has_sell and units == Decimal("0"),
    )

    p_val = portfolio_value.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)
    diff = (p_val - benchmark_value).quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)

    if portfolio_xirr.rate is not None and bench_xirr.rate is not None:
        xirr_diff: str | None = str(
            (Decimal(portfolio_xirr.rate) - Decimal(bench_xirr.rate)).quantize(
                RATE_DIFF_QUANT, rounding=ROUND_HALF_UP
            )
        )
    else:
        xirr_diff = None

    return BenchmarkComparisonResult(
        benchmark_value=benchmark_value,
        portfolio_value=p_val,
        difference=diff,
        benchmark_xirr=bench_xirr,
        portfolio_xirr=portfolio_xirr,
        xirr_difference=xirr_diff,
        benchmark_units=units,
        terminal_nav=term_pt.nav,
        terminal_nav_date=term_pt.nav_date,
        flags=BenchmarkFlags(
            benchmark_insufficient_units=insufficient_units,
            benchmark_history_starts_late=history_starts_late,
            nav_gap_days=nav_gap_days,
            nav_gap_count=nav_gap_count,
        ),
    )
