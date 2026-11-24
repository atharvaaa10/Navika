"""Unit tests for financial goal parsing, unit conversion, and calendar horizon math."""

from datetime import date
from decimal import Decimal

import pytest

from app.ai.goal_parse import calculate_target_date, convert_amount, structure_goal_draft
from app.core.errors import GoalParseFailedError


def test_convert_amount_units_and_denominations() -> None:
    """Verify exact Decimal conversion across denominations."""
    assert convert_amount(25, "lakh") == Decimal("2500000.00")
    assert convert_amount(1.5, "crore") == Decimal("15000000.00")
    assert convert_amount(50, "thousand") == Decimal("50000.00")
    assert convert_amount("12000.50", "units") == Decimal("12000.50")


def test_convert_amount_rejects_negative_or_zero() -> None:
    """Verify non-positive amounts raise GoalParseFailedError."""
    with pytest.raises(GoalParseFailedError):
        convert_amount(0, "lakh")
    with pytest.raises(GoalParseFailedError):
        convert_amount(-5, "crore")


def test_convert_amount_rejects_sub_cent() -> None:
    """Verify amounts with >2 decimal places after multiplier are rejected."""
    with pytest.raises(GoalParseFailedError):
        convert_amount("10.001", "units")


def test_calculate_target_date_clamping() -> None:
    """Verify target date adds calendar months and clamps day to end of month."""
    today = date(2024, 1, 31)
    # Add 1 month to Jan 31 -> Feb 29 (leap year 2024)
    target = calculate_target_date(today, 1, "months")
    assert target == date(2024, 2, 29)

    today_nonleap = date(2025, 1, 31)
    # Add 1 month to Jan 31 -> Feb 28 (non-leap year 2025)
    target_nonleap = calculate_target_date(today_nonleap, 1, "months")
    assert target_nonleap == date(2025, 2, 28)


def test_calculate_target_date_years() -> None:
    """Verify adding years."""
    today = date(2026, 11, 24)
    target = calculate_target_date(today, 5, "years")
    assert target == date(2031, 11, 24)


def test_structure_goal_draft() -> None:
    """Verify structured payload output from extracted parameters."""
    today = date(2026, 11, 24)
    raw_args = {
        "name": "House Down Payment",
        "target": {"value": 25, "unit": "lakh"},
        "horizon": {"value": 5, "unit": "years"},
        "monthly_sip": {"value": 20, "unit": "thousand"},
    }
    draft = structure_goal_draft(raw_args, clock_date=today)

    assert draft["name"] == "House Down Payment"
    assert draft["target_amount"] == "2500000.00"
    assert draft["target_date"] == "2031-11-24"
    assert draft["manual_monthly_sip"] == "20000.00"
