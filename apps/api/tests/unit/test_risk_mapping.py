"""Unit tests for canonical portfolio risk mapping."""

import json
from pathlib import Path

from app.services.risk_mapping import (
    HYBRID_EQUITY_FRACTIONS,
    MAX_VOLATILITY_POINTS,
    MIN_VOLATILITY_POINTS,
    VOLATILITY_POINTS,
    get_hybrid_equity_fraction,
    get_volatility_points,
)


def test_every_canonical_tuple_is_mapped() -> None:
    """Assert that every canonical classification from docs/classification.json exists in VOLATILITY_POINTS."""
    # Search for classification.json in standard locations (repo root or apps/api)
    candidates = [
        Path(__file__).resolve().parents[3] / "docs" / "classification.json",
        Path(__file__).resolve().parents[2] / "docs" / "classification.json",
        Path(__file__).resolve().parents[1] / "docs" / "classification.json",
        Path("/app/docs/classification.json"),
    ]
    classification_path = next((p for p in candidates if p.exists()), None)
    assert classification_path is not None, "docs/classification.json must exist"

    with open(classification_path, encoding="utf-8") as f:
        data = json.load(f)

    classifications = data["classifications"]
    assert len(classifications) > 0

    missing_tuples = []
    for item in classifications:
        key = (item["asset_class"], item["sub_category"])
        if key not in VOLATILITY_POINTS:
            missing_tuples.append(key)

    assert not missing_tuples, f"VOLATILITY_POINTS is missing canonical tuples: {missing_tuples}"


def test_volatility_points_bounds_and_constants() -> None:
    """Verify points bounds and exposed min/max values."""
    assert MIN_VOLATILITY_POINTS == 2
    assert MAX_VOLATILITY_POINTS == 15

    for key, points in VOLATILITY_POINTS.items():
        assert MIN_VOLATILITY_POINTS <= points <= MAX_VOLATILITY_POINTS, (
            f"Volatility points for {key} ({points}) outside [{MIN_VOLATILITY_POINTS}, {MAX_VOLATILITY_POINTS}]"
        )


def test_hybrid_equity_fractions_completeness() -> None:
    """Verify hybrid equity fractions for all canonical hybrid sub-categories."""
    canonical_hybrids = [
        "aggressive-hybrid",
        "balanced-advantage",
        "balanced-hybrid",
        "conservative-hybrid",
        "equity-savings",
        "index-hybrid",
        "multi-asset-allocation",
        "arbitrage",
    ]

    for sub_cat in canonical_hybrids:
        assert sub_cat in HYBRID_EQUITY_FRACTIONS
        frac = get_hybrid_equity_fraction(sub_cat)
        assert 0 <= frac <= 1


def test_volatility_helper_fallbacks() -> None:
    """Verify helper behavior for mapped and unmapped categories."""
    assert get_volatility_points("debt", "liquid") == 2
    assert get_volatility_points("gold", "gold-etf") == 3
    assert get_volatility_points("equity", "small-cap") == 15
    assert get_volatility_points("equity", "large-cap") == 5
    assert get_volatility_points("other", None) == 5

    # Unmapped fallbacks
    assert get_volatility_points("debt", "unmapped") == 2
    assert get_volatility_points("gold", "unmapped") == 3
    assert get_volatility_points("equity", "unmapped") == 8
    assert get_volatility_points("hybrid", "unmapped") == 6
    assert get_volatility_points("unknown_class", "unknown") == 5
