"""Canonical mapping for portfolio risk scoring: volatility points and hybrid equity fractions.

Keyed by canonical (asset_class, sub_category) as defined in docs/classification.json.
"""

from decimal import Decimal

# Min and Max volatility points across all canonical mappings (exposed for documentation and tests)
MIN_VOLATILITY_POINTS: int = 2
MAX_VOLATILITY_POINTS: int = 15

# Canonical mapping of (asset_class, sub_category) to volatility points (0 to 15)
VOLATILITY_POINTS: dict[tuple[str, str | None], int] = {
    # --- Debt (fixed at 2 points for all debt sub-categories) ---
    ("debt", "10-year-gilt"): 2,
    ("debt", "banking-and-psu"): 2,
    ("debt", "corporate-bond"): 2,
    ("debt", "credit-risk"): 2,
    ("debt", "dynamic-bond"): 2,
    ("debt", "dynamic-term"): 2,
    ("debt", "fixed-term-plan"): 2,
    ("debt", "floater"): 2,
    ("debt", "gilt"): 2,
    ("debt", "income"): 2,
    ("debt", "index-debt"): 2,
    ("debt", "interval-income"): 2,
    ("debt", "liquid"): 2,
    ("debt", "long-duration"): 2,
    ("debt", "long-term"): 2,
    ("debt", "low-duration"): 2,
    ("debt", "medium-duration"): 2,
    ("debt", "medium-term"): 2,
    ("debt", "medium-to-long-duration"): 2,
    ("debt", "medium-to-long-term"): 2,
    ("debt", "money-market"): 2,
    ("debt", "other-debt"): 2,
    ("debt", "overnight"): 2,
    ("debt", "sectoral"): 2,
    ("debt", "short-duration"): 2,
    ("debt", "short-term"): 2,
    ("debt", "ultra-short-duration"): 2,
    ("debt", "ultra-short-term"): 2,
    ("debt", "ultra-short-to-short-term"): 2,
    # --- Gold (fixed at 3 points) ---
    ("gold", "gold-etf"): 3,
    # --- Equity ---
    ("equity", "small-cap"): 15,  # Fixed SIP Tracker value
    ("equity", "sectoral"): 13,  # Sectoral/thematic tier
    ("equity", "sectoral-thematic"): 13,
    ("equity", "thematic"): 13,
    ("equity", "mid-cap"): 10,  # Fixed SIP Tracker value
    ("equity", "multi-cap"): 9,  # Multi-cap tier
    ("equity", "focused"): 9,  # High conviction multi-cap tier
    ("equity", "international"): 9,  # International tier
    ("equity", "flexi-cap"): 8,  # Fixed SIP Tracker value
    ("equity", "large-and-mid-cap"): 8,  # Large & mid-cap tier
    ("equity", "elss"): 8,  # ELSS tier
    ("equity", "contra"): 8,  # Value/contra tier
    ("equity", "dividend-yield"): 8,  # Dividend yield tier
    ("equity", "growth"): 8,  # Growth tier
    ("equity", "value"): 8,  # Value tier
    ("equity", "index"): 6,  # Equity index tier
    ("equity", "large-cap"): 5,  # Fixed SIP Tracker value
    # --- Hybrid (between 4 and 8 by equity fraction) ---
    ("hybrid", "aggressive-hybrid"): 8,  # 75% equity fraction
    ("hybrid", "balanced-advantage"): 6,  # 50% equity fraction
    ("hybrid", "balanced-hybrid"): 6,  # 50% equity fraction
    ("hybrid", "multi-asset-allocation"): 6,  # 50% equity fraction
    ("hybrid", "index-hybrid"): 6,  # 50% equity fraction
    ("hybrid", "equity-savings"): 5,  # 35% equity fraction
    ("hybrid", "conservative-hybrid"): 4,  # 20% equity fraction
    ("hybrid", "arbitrage"): 4,  # 0% equity fraction
    # --- Other (fixed at 5 points) ---
    ("other", None): 5,
    ("other", "fof"): 5,
    ("other", "life-cycle"): 5,
    ("other", "silver"): 5,
    ("other", "silver-etf"): 5,
    ("other", "solution-oriented"): 5,
    ("other", "unknown"): 5,
}

# Estimated equity fractions for hybrid sub-categories
HYBRID_EQUITY_FRACTIONS: dict[str, Decimal] = {
    "aggressive-hybrid": Decimal("0.75"),
    "balanced-advantage": Decimal("0.50"),
    "balanced-hybrid": Decimal("0.50"),
    "multi-asset-allocation": Decimal("0.50"),
    "index-hybrid": Decimal("0.50"),
    "equity-savings": Decimal("0.35"),
    "conservative-hybrid": Decimal("0.20"),
    "arbitrage": Decimal("0.00"),
}


def get_volatility_points(asset_class: str, sub_category: str | None) -> int:
    """Retrieve volatility points for an asset class and sub-category."""
    key = (asset_class.lower(), sub_category.lower() if sub_category else None)
    if key in VOLATILITY_POINTS:
        return VOLATILITY_POINTS[key]
    # Fallback to tier defaults if an unmapped category appears
    if asset_class.lower() == "debt":
        return 2
    if asset_class.lower() == "gold":
        return 3
    if asset_class.lower() == "equity":
        return 8
    if asset_class.lower() == "hybrid":
        return 6
    return 5


def get_hybrid_equity_fraction(sub_category: str | None) -> Decimal:
    """Retrieve estimated equity fraction for a hybrid sub-category."""
    if not sub_category:
        return Decimal("0.50")
    return HYBRID_EQUITY_FRACTIONS.get(sub_category.lower(), Decimal("0.50"))
