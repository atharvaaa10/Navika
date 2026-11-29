"""Unit tests for pure benchmark comparison engine."""

from datetime import date
from decimal import Decimal

from app.services.benchmark import (
    BenchmarkNavPoint,
    BenchmarkTxnInput,
    compute_benchmark_comparison,
)
from app.services.xirr import XirrResult


def _dummy_portfolio_xirr() -> XirrResult:
    return XirrResult(
        rate="0.250000",
        reason=None,
        short_period=False,
        ambiguous=False,
        flows_count=3,
        first_flow_date="2025-01-01",
        last_flow_date="2026-01-01",
        excluded_funds=0,
    )


def test_benchmark_hand_computed_example() -> None:
    """Hand check: buy 1000 @ NAV 10 (100 units), buy 1000 @ NAV 20 (50 units) -> 150 units @ NAV 25 = 3750.00."""
    res = compute_benchmark_comparison(
        txns=[
            BenchmarkTxnInput(txn_date=date(2025, 1, 1), txn_type="buy", amount=Decimal("1000.00")),
            BenchmarkTxnInput(txn_date=date(2025, 7, 1), txn_type="buy", amount=Decimal("1000.00")),
            # dividend_reinvest must be ignored
            BenchmarkTxnInput(
                txn_date=date(2025, 9, 1), txn_type="dividend_reinvest", amount=Decimal("500.00")
            ),
        ],
        benchmark_nav_points=[
            BenchmarkNavPoint(nav_date=date(2025, 1, 1), nav=Decimal("10.00")),
            BenchmarkNavPoint(nav_date=date(2025, 7, 1), nav=Decimal("20.00")),
            BenchmarkNavPoint(nav_date=date(2026, 1, 1), nav=Decimal("25.00")),
        ],
        portfolio_value=Decimal("3600.00"),
        portfolio_xirr=_dummy_portfolio_xirr(),
        terminal_date=date(2026, 1, 1),
    )
    assert res.benchmark_units == Decimal("150.0000") or res.benchmark_units == Decimal("150")
    assert res.benchmark_value == Decimal("3750.00")
    assert res.portfolio_value == Decimal("3600.00")
    assert res.difference == Decimal("-150.00")
    assert res.flags.benchmark_insufficient_units is False
    assert res.flags.benchmark_history_starts_late is False
    assert res.flags.nav_gap_days == 0
    assert res.flags.nav_gap_count == 0
    assert res.benchmark_xirr.rate is not None


def test_benchmark_sell_clamping_and_late_history_gaps() -> None:
    """Verify late history flag, nav_gap_days tracking, and sell unit clamping."""
    res = compute_benchmark_comparison(
        txns=[
            BenchmarkTxnInput(txn_date=date(2025, 1, 1), txn_type="buy", amount=Decimal("1000.00")),
            BenchmarkTxnInput(
                txn_date=date(2025, 6, 1), txn_type="sell", amount=Decimal("5000.00")
            ),
        ],
        benchmark_nav_points=[
            # Benchmark starts 10 days after first txn!
            BenchmarkNavPoint(nav_date=date(2025, 1, 11), nav=Decimal("20.00")),
            BenchmarkNavPoint(nav_date=date(2025, 6, 5), nav=Decimal("10.00")),
            BenchmarkNavPoint(nav_date=date(2026, 1, 1), nav=Decimal("12.00")),
        ],
        portfolio_value=Decimal("500.00"),
        portfolio_xirr=_dummy_portfolio_xirr(),
        terminal_date=date(2026, 1, 1),
    )
    assert res.flags.benchmark_history_starts_late is True
    assert res.flags.benchmark_insufficient_units is True
    assert res.flags.nav_gap_days == 14
    assert res.flags.nav_gap_count == 2
    assert res.benchmark_units == Decimal("0")
    assert res.benchmark_value == Decimal("0.00")
    assert res.difference == Decimal("500.00")
