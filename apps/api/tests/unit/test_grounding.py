"""Unit tests for advisory numeric grounding regex scanner."""

from decimal import Decimal

from app.ai.grounding import find_ungrounded_numbers


def test_grounding_currencies_and_denominations() -> None:
    """Verify currency extraction for ₹, Rs., and INR."""
    tool_results: list[dict[str, str]] = [
        {"total_value": "125000.00", "equity": "50000.00", "debt": "75000.00"}
    ]
    # Grounded text
    text_grounded = (
        "Your portfolio is worth ₹1,25,000.00, with Rs. 50,000 in equity and INR 75,000 in debt."
    )
    ungrounded = find_ungrounded_numbers(text=text_grounded, tool_results=tool_results)
    assert len(ungrounded) == 0

    # Hallucinated currency
    text_unverified = "Your portfolio has ₹99,999.00 in cash."
    ungrounded_bad = find_ungrounded_numbers(text=text_unverified, tool_results=tool_results)
    assert len(ungrounded_bad) == 1
    assert ungrounded_bad[0]["value"] == "99999.00"
    assert ungrounded_bad[0]["kind"] == "currency"


def test_grounding_lakh_crore() -> None:
    """Verify Indian numeric denominations (Lakh, Crore)."""
    tool_results: list[dict[str, str]] = [{"target": "25000000.00", "sip": "125000.00"}]
    text = "Target is 2.5 Crore, and current SIP is 1.25 Lakh."
    ungrounded = find_ungrounded_numbers(text=text, tool_results=tool_results)
    assert len(ungrounded) == 0

    # Unverified crore
    text_bad = "Target is 5.0 Crore."
    ungrounded_bad = find_ungrounded_numbers(text=text_bad, tool_results=tool_results)
    assert len(ungrounded_bad) == 1
    assert Decimal(ungrounded_bad[0]["value"]) == Decimal("50000000.00")


def test_grounding_percentages() -> None:
    """Verify percentage values."""
    tool_results: list[dict[str, str]] = [{"cagr": "14.25", "drift": "5.5"}]
    text = "The annualized return is 14.25% with a drift of 5.5%."
    ungrounded = find_ungrounded_numbers(text=text, tool_results=tool_results)
    assert len(ungrounded) == 0

    text_bad = "Expected return is 25.0%."
    ungrounded_bad = find_ungrounded_numbers(text=text_bad, tool_results=tool_results)
    assert len(ungrounded_bad) == 1
    assert ungrounded_bad[0]["value"] == "25.0"


def test_ignored_integers_and_years() -> None:
    """Verify bare integers between 0-100 and years 1990-2100 are ignored when unadorned."""
    tool_results: list[dict[str, str]] = []
    text = "In 2026, you hold 3 portfolios across 12 funds."
    ungrounded = find_ungrounded_numbers(text=text, tool_results=tool_results)
    assert len(ungrounded) == 0
