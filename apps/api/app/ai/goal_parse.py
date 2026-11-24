"""Pure financial goal natural-language extraction, unit conversion, and calendar horizon math."""

import calendar
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.constants import GOAL_MAX_AMOUNT, GOAL_MAX_YEARS, GOAL_MIN_AMOUNT
from app.core.errors import GoalParseFailedError


def convert_amount(value: float | int | str, unit: str) -> Decimal:
    """Convert value and unit ('units', 'thousand', 'lakh', 'crore') to exact Decimal.

    Rejects non-positive amounts, amounts exceeding GOAL_MAX_AMOUNT,
    and amounts with more than 2 decimal places after conversion.
    """
    try:
        dec_val = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as e:
        raise GoalParseFailedError(f"Invalid numeric amount '{value}'") from e

    unit_lower = unit.lower().strip()
    multiplier = Decimal("1")
    if unit_lower in ("lakh", "lakhs", "lac", "lacs"):
        multiplier = Decimal("100000")
    elif unit_lower in ("crore", "crores", "cr"):
        multiplier = Decimal("10000000")
    elif unit_lower in ("thousand", "thousands", "k"):
        multiplier = Decimal("1000")
    elif unit_lower in ("units", "rupee", "rupees", "inr", ""):
        multiplier = Decimal("1")
    else:
        raise GoalParseFailedError(f"Unrecognized amount unit '{unit}'")

    converted = dec_val * multiplier

    if converted <= Decimal("0"):
        raise GoalParseFailedError("Goal target amount must be strictly positive")

    # Reject if more than 2 decimal places after conversion
    exp = converted.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        raise GoalParseFailedError(
            f"Amount '{converted}' has more than 2 decimal places after conversion"
        )

    if converted < GOAL_MIN_AMOUNT or converted > GOAL_MAX_AMOUNT:
        raise GoalParseFailedError(
            f"Amount '{converted}' is outside permitted range (₹{GOAL_MIN_AMOUNT} to ₹{GOAL_MAX_AMOUNT})"
        )

    return converted.quantize(Decimal("0.01"))


def calculate_target_date(
    today: date,
    horizon_value: int | float,
    horizon_unit: str,
) -> date:
    """Calculate target calendar date by adding years or months and clamping to last day of month."""
    unit_lower = horizon_unit.lower().strip()
    try:
        val = int(horizon_value)
    except (ValueError, TypeError) as e:
        raise GoalParseFailedError(f"Invalid horizon value '{horizon_value}'") from e

    if val <= 0:
        raise GoalParseFailedError("Horizon duration must be greater than zero")

    total_months = val * 12 if "year" in unit_lower else val

    # Calendar month arithmetic
    year = today.year + (today.month + total_months - 1) // 12
    month = (today.month + total_months - 1) % 12 + 1

    # Clamp day to maximum days in the target year/month
    max_days = calendar.monthrange(year, month)[1]
    day = min(today.day, max_days)

    target_dt = date(year, month, day)

    if target_dt <= today:
        raise GoalParseFailedError("Target date must be strictly in the future")

    max_target_year = today.year + GOAL_MAX_YEARS
    if target_dt.year > max_target_year or (
        target_dt.year == max_target_year
        and (target_dt.month, target_dt.day) > (today.month, today.day)
    ):
        raise GoalParseFailedError(
            f"Target date cannot exceed {GOAL_MAX_YEARS} years into the future"
        )

    return target_dt


def structure_goal_draft(
    raw_args: dict[str, Any],
    clock_date: date,
) -> dict[str, Any]:
    """Structure and validate raw extracted parameters into a goal draft payload."""
    name = str(raw_args.get("name") or "Financial Goal").strip()[:100]

    # 1. Target Amount
    target_obj = raw_args.get("target") or {}
    if not isinstance(target_obj, dict) or "value" not in target_obj:
        raise GoalParseFailedError("Goal target amount is required")
    target_amount = convert_amount(target_obj["value"], target_obj.get("unit", "units"))

    # 2. Target Date / Horizon
    if "target_date" in raw_args and raw_args["target_date"]:
        try:
            target_date = date.fromisoformat(str(raw_args["target_date"]))
            if target_date <= clock_date:
                raise GoalParseFailedError("Target date must be in the future")
        except ValueError as e:
            raise GoalParseFailedError("Invalid target_date format. Expected YYYY-MM-DD") from e
    elif "horizon" in raw_args and isinstance(raw_args["horizon"], dict):
        h = raw_args["horizon"]
        target_date = calculate_target_date(clock_date, h.get("value", 1), h.get("unit", "years"))
    else:
        raise GoalParseFailedError("Goal horizon or target_date is required")

    # 3. Optional Manual Monthly SIP
    monthly_sip_str = "0.00"
    if "monthly_sip" in raw_args and raw_args["monthly_sip"]:
        sip_obj = raw_args["monthly_sip"]
        if isinstance(sip_obj, dict) and "value" in sip_obj:
            monthly_sip_str = str(convert_amount(sip_obj["value"], sip_obj.get("unit", "units")))

    # 4. Optional Manual Current Value
    current_val_str = "0.00"
    if "current_value" in raw_args and raw_args["current_value"]:
        val_obj = raw_args["current_value"]
        if isinstance(val_obj, dict) and "value" in val_obj:
            current_val_str = str(convert_amount(val_obj["value"], val_obj.get("unit", "units")))

    warnings: list[str] = []
    if target_amount > Decimal("100000000.00"):
        warnings.append("High target amount (> ₹10 Crore) requires substantial ongoing investment.")

    return {
        "name": name,
        "target_amount": str(target_amount),
        "target_date": target_date.isoformat(),
        "manual_current_value": current_val_str,
        "manual_monthly_sip": monthly_sip_str,
        "warnings": warnings,
    }
