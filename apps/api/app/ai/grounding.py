"""Pure numeric grounding verification checking model claims against tool results."""

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

CRORE_MULTIPLIER: Decimal = Decimal("10000000")
LAKH_MULTIPLIER: Decimal = Decimal("100000")


def _extract_tool_numbers(tool_results: list[Any]) -> set[Decimal]:
    """Parse all numeric values (including comma-formatted and lakh/crore) from tool payloads."""
    tool_numbers: set[Decimal] = set()
    num_pattern = re.compile(r"(?<![A-Za-z0-9_])-?\b\d+(?:,\d+)*(?:\.\d+)?\b")
    lakh_crore_pattern = re.compile(
        r"(?:₹|Rs\.?|INR)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(lakh|crore)s?\b",
        re.IGNORECASE,
    )

    for item in tool_results:
        text = json.dumps(item) if isinstance(item, (dict, list)) else str(item)
        for match in num_pattern.finditer(text):
            s = match.group(0).replace(",", "")
            try:
                tool_numbers.add(Decimal(s))
            except InvalidOperation:
                continue
        for lc_match in lakh_crore_pattern.finditer(text):
            s = lc_match.group(1).replace(",", "")
            unit = lc_match.group(2).lower()
            mult = LAKH_MULTIPLIER if unit == "lakh" else CRORE_MULTIPLIER
            try:
                tool_numbers.add(Decimal(s) * mult)
            except InvalidOperation:
                continue

    return tool_numbers


def find_ungrounded_numbers(
    answer_text: str | None = None,
    tool_result_texts: list[Any] | None = None,
    *,
    text: str | None = None,
    tool_results: list[Any] | None = None,
) -> list[dict[str, Any]]:
    """Identify numbers in text that cannot be verified in tool results.

    Advisory check:
    - Currency amounts: matched within 0.5 tolerance.
    - Percentages: matched within 0.05 tolerance.
    - Lakh / Crore forms: matched within 0.5% tolerance.
    - Bare integers 0 to 100 without currency/% are ignored.
    - 4-digit years (1990 to 2100) and dates (YYYY-MM-DD) are ignored.
    """
    target_text = text if text is not None else (answer_text or "")
    tools = tool_results if tool_results is not None else (tool_result_texts or [])

    tool_numbers = _extract_tool_numbers(tools)
    ungrounded: list[dict[str, Any]] = []

    # 1. Mask out dates (YYYY-MM-DD or DD/MM/YYYY) and standalone years (1990-2100)
    masked_text = re.sub(r"\b(19\d\d|20\d\d|2100)-\d{2}-\d{2}\b", " [DATE] ", target_text)
    masked_text = re.sub(r"\b\d{2}/\d{2}/(19\d\d|20\d\d|2100)\b", " [DATE] ", masked_text)

    # 2. Extract Lakh and Crore expressions (e.g. "₹9.6 lakh", "1.5 crore", "Rs. 50 lakh")
    lakh_crore_pattern = re.compile(
        r"(?:₹|Rs\.?|INR)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(lakh|crore)s?\b",
        re.IGNORECASE,
    )
    for match in lakh_crore_pattern.finditer(masked_text):
        raw_val_str = match.group(1).replace(",", "")
        unit = match.group(2).lower()
        try:
            val = Decimal(raw_val_str)
            multiplier = LAKH_MULTIPLIER if unit == "lakh" else CRORE_MULTIPLIER
            num_val = val * multiplier

            # Tolerance: within 0.5% relative tolerance
            is_grounded = any(
                abs(t - num_val) <= (num_val * Decimal("0.005")) for t in tool_numbers
            )
            if not is_grounded:
                ungrounded.append(
                    {
                        "raw": match.group(0),
                        "value": str(num_val),
                        "kind": "lakh_crore",
                        "context": match.group(0),
                    }
                )
        except InvalidOperation:
            pass

    # Mask already-handled lakh/crore spans so they aren't re-extracted as bare numbers
    masked_text = lakh_crore_pattern.sub(" [LAKH_CRORE] ", masked_text)

    # 3. Extract Currency amounts (₹, Rs, INR, with Indian digit commas)
    currency_pattern = re.compile(
        r"(?:₹|Rs\.?|INR)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
        re.IGNORECASE,
    )
    for match in currency_pattern.finditer(masked_text):
        raw_val_str = match.group(1).replace(",", "")
        try:
            num_val = Decimal(raw_val_str)
            # Currency tolerance: within 0.5 (whole rupee rounding)
            is_grounded = any(abs(t - num_val) <= Decimal("0.5") for t in tool_numbers)
            if not is_grounded:
                ungrounded.append(
                    {
                        "raw": match.group(0),
                        "value": str(num_val),
                        "kind": "currency",
                        "context": match.group(0),
                    }
                )
        except InvalidOperation:
            pass

    masked_text = currency_pattern.sub(" [CURRENCY] ", masked_text)

    # 4. Extract Percentages (e.g. "50%", "50.0%", "12.5%")
    percent_pattern = re.compile(r"(\d+(?:\.\d+)?)\s*%")
    for match in percent_pattern.finditer(masked_text):
        raw_val_str = match.group(1)
        try:
            num_val = Decimal(raw_val_str)
            # Percentage tolerance: within 0.05
            is_grounded = any(abs(t - num_val) <= Decimal("0.05") for t in tool_numbers)
            if not is_grounded:
                ungrounded.append(
                    {
                        "raw": match.group(0),
                        "value": str(num_val),
                        "kind": "percent",
                        "context": match.group(0),
                    }
                )
        except InvalidOperation:
            pass

    masked_text = percent_pattern.sub(" [PERCENT] ", masked_text)

    # 5. Extract remaining bare numbers (with decimals or commas)
    bare_num_pattern = re.compile(r"\b\d+(?:,\d+)*(?:\.\d+)?\b")
    for match in bare_num_pattern.finditer(masked_text):
        raw_val_str = match.group(0).replace(",", "")
        try:
            num_val = Decimal(raw_val_str)

            # Ignore bare integers 0 to 100
            if "." not in raw_val_str and Decimal("0") <= num_val <= Decimal("100"):
                continue

            # Ignore 4-digit years 1990 to 2100
            if "." not in raw_val_str and Decimal("1990") <= num_val <= Decimal("2100"):
                continue

            # Check if grounded within 0.5
            is_grounded = any(abs(t - num_val) <= Decimal("0.5") for t in tool_numbers)
            if not is_grounded:
                ungrounded.append(
                    {
                        "raw": match.group(0),
                        "value": str(num_val),
                        "kind": "number",
                        "context": match.group(0),
                    }
                )
        except InvalidOperation:
            pass

    return ungrounded
