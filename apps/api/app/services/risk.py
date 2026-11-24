"""Pure portfolio risk scoring engine (4-factor model).

Factors:
1. Equity share (0 to 40): equity positions + hybrid equity share.
2. Small-cap share (0 to 25): equity/small-cap positions.
3. Concentration (0 to 20): largest scheme_code share of total.
4. Volatility (0 to 15): value-weighted average of canonical volatility points.

Clamped to 0..100, quantized to integer, derived labels Conservative / Moderate / Aggressive.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.core.constants import (
    CONCENTRATION_BANDS,
    DISCLAIMER,
    RISK_AGGRESSIVE_MIN,
    RISK_MODERATE_MIN,
    RISK_WEIGHT_CONCENTRATION,
    RISK_WEIGHT_EQUITY,
    RISK_WEIGHT_SMALL_CAP,
    RISK_WEIGHT_VOLATILITY,
)
from app.services.risk_mapping import get_hybrid_equity_fraction, get_volatility_points

RISK_METHODOLOGY_VERSION: int = 1
RISK_METHODOLOGY_NOTE: str = (
    "The 4-factor risk score is calculated at the category level and is approximate. "
    "It evaluates asset class equity exposure, small-cap concentration, single-fund concentration, "
    "and category-level historical volatility. It is not based on individual portfolio holdings "
    "or securities and does not constitute investment advice."
)


@dataclass(frozen=True)
class RiskInputPosition:
    """Input representation of an open holding for risk scoring."""

    scheme_code: int
    name: str
    asset_class: str
    sub_category: str | None
    current_value: Decimal
    nav_source: str = "amfi_latest"
    is_stale: bool = False


@dataclass(frozen=True)
class RiskFactorDetail:
    """Breakdown of an individual factor within the risk model."""

    key: str  # equity, small_cap, concentration, volatility
    score: Decimal
    max: int
    detail: dict[str, Any]
    explanation: str


@dataclass(frozen=True)
class LargestHoldingDetail:
    """Details of the largest single position by scheme code."""

    scheme_code: int
    name: str
    share_pct: Decimal


@dataclass(frozen=True)
class RiskFlags:
    """Data quality and estimation flags for risk score."""

    fallback_positions: int
    stale_positions: int
    hybrid_equity_estimated: bool


@dataclass(frozen=True)
class RiskScoreResult:
    """Complete result of a pure risk score evaluation."""

    scope: str
    score: int | None
    label: str | None
    reason: str | None
    total_value: Decimal
    factors: list[RiskFactorDetail]
    largest_holding: LargestHoldingDetail | None
    flags: RiskFlags
    methodology_version: int
    methodology_note: str
    disclaimer: str


def score_risk(
    positions: Sequence[RiskInputPosition],
    scope: str = "portfolio",
) -> RiskScoreResult:
    """Compute 4-factor risk score for a sequence of open positions.

    Pure mathematical engine: Plain Decimals, no DB access, no network.
    """
    # Filter to non-negative current values
    active_positions = [p for p in positions if p.current_value > Decimal("0.00")]
    total_value = sum((p.current_value for p in active_positions), Decimal("0.00"))

    # Track data quality flags
    fallback_count = sum(1 for p in positions if p.nav_source == "fallback_cost")
    stale_count = sum(1 for p in positions if p.is_stale)
    has_hybrid = any(p.asset_class.lower() == "hybrid" for p in active_positions)

    flags = RiskFlags(
        fallback_positions=fallback_count,
        stale_positions=stale_count,
        hybrid_equity_estimated=has_hybrid,
    )

    if not active_positions or total_value <= Decimal("0.00"):
        return RiskScoreResult(
            scope=scope,
            score=None,
            label=None,
            reason="NO_HOLDINGS",
            total_value=Decimal("0.00"),
            factors=[],
            largest_holding=None,
            flags=flags,
            methodology_version=RISK_METHODOLOGY_VERSION,
            methodology_note=RISK_METHODOLOGY_NOTE,
            disclaimer=DISCLAIMER,
        )

    # 1. Equity Share Factor (Weight: 40)
    # Sum pure equity + hybrid * estimated equity fraction
    pure_equity_val = sum(
        (p.current_value for p in active_positions if p.asset_class.lower() == "equity"),
        Decimal("0.00"),
    )
    hybrid_equity_val = sum(
        (
            p.current_value * get_hybrid_equity_fraction(p.sub_category)
            for p in active_positions
            if p.asset_class.lower() == "hybrid"
        ),
        Decimal("0.00"),
    )
    total_equity_val = pure_equity_val + hybrid_equity_val
    equity_share_pct = (total_equity_val / total_value) * Decimal("100")
    equity_score = ((equity_share_pct / Decimal("100")) * Decimal(RISK_WEIGHT_EQUITY)).quantize(
        Decimal("0.01"), ROUND_HALF_UP
    )

    equity_factor = RiskFactorDetail(
        key="equity",
        score=equity_score,
        max=RISK_WEIGHT_EQUITY,
        detail={"share_pct": equity_share_pct.quantize(Decimal("0.01"), ROUND_HALF_UP)},
        explanation=f"Effective equity exposure of {equity_share_pct.quantize(Decimal('0.01'), ROUND_HALF_UP)}% contributes {equity_score} points.",
    )

    # 2. Small-Cap Share Factor (Weight: 25)
    small_cap_val = sum(
        (
            p.current_value
            for p in active_positions
            if p.asset_class.lower() == "equity"
            and p.sub_category
            and p.sub_category.lower() == "small-cap"
        ),
        Decimal("0.00"),
    )
    small_cap_share_pct = (small_cap_val / total_value) * Decimal("100")
    small_cap_score = (
        (small_cap_share_pct / Decimal("100")) * Decimal(RISK_WEIGHT_SMALL_CAP)
    ).quantize(Decimal("0.01"), ROUND_HALF_UP)

    small_cap_factor = RiskFactorDetail(
        key="small_cap",
        score=small_cap_score,
        max=RISK_WEIGHT_SMALL_CAP,
        detail={"share_pct": small_cap_share_pct.quantize(Decimal("0.01"), ROUND_HALF_UP)},
        explanation=f"Small-cap equity allocation of {small_cap_share_pct.quantize(Decimal('0.01'), ROUND_HALF_UP)}% contributes {small_cap_score} points.",
    )

    # 3. Concentration Factor (Weight: 20)
    # Aggregate positions by scheme_code to identify largest holding
    scheme_totals: dict[int, Decimal] = {}
    scheme_names: dict[int, str] = {}
    for p in active_positions:
        scheme_totals[p.scheme_code] = (
            scheme_totals.get(p.scheme_code, Decimal("0.00")) + p.current_value
        )
        scheme_names[p.scheme_code] = p.name

    largest_code = max(scheme_totals.keys(), key=lambda code: scheme_totals[code])
    largest_val = scheme_totals[largest_code]
    largest_share_pct = (largest_val / total_value) * Decimal("100")

    # Concentration band check using unrounded Decimal comparison
    conc_points = 0
    for threshold, points in CONCENTRATION_BANDS:
        if threshold == Decimal("50.00"):
            if largest_share_pct > threshold:  # strict inequality for 50%
                conc_points = points
                break
        else:
            if largest_share_pct >= threshold:
                conc_points = points
                break

    conc_score = Decimal(conc_points).quantize(Decimal("0.01"))
    concentration_factor = RiskFactorDetail(
        key="concentration",
        score=conc_score,
        max=RISK_WEIGHT_CONCENTRATION,
        detail={"share_pct": largest_share_pct.quantize(Decimal("0.01"), ROUND_HALF_UP)},
        explanation=f"Largest single fund accounts for {largest_share_pct.quantize(Decimal('0.01'), ROUND_HALF_UP)}% of portfolio ({conc_points} points).",
    )

    largest_holding = LargestHoldingDetail(
        scheme_code=largest_code,
        name=scheme_names[largest_code],
        share_pct=largest_share_pct.quantize(Decimal("0.01"), ROUND_HALF_UP),
    )

    # 4. Volatility Factor (Weight: 15)
    # Value-weighted average of canonical volatility points
    weighted_vol_points = sum(
        (
            p.current_value * Decimal(get_volatility_points(p.asset_class, p.sub_category))
            for p in active_positions
        ),
        Decimal("0.00"),
    )
    vol_avg = (weighted_vol_points / total_value).quantize(Decimal("0.01"), ROUND_HALF_UP)
    volatility_score = vol_avg

    volatility_factor = RiskFactorDetail(
        key="volatility",
        score=volatility_score,
        max=RISK_WEIGHT_VOLATILITY,
        detail={"points": vol_avg},
        explanation=f"Weighted category volatility score is {vol_avg} out of {RISK_WEIGHT_VOLATILITY}.",
    )

    # Final Score & Label
    factors = [equity_factor, small_cap_factor, concentration_factor, volatility_factor]
    raw_sum = equity_score + small_cap_score + conc_score + volatility_score
    final_int_score = int(raw_sum.quantize(Decimal("1"), ROUND_HALF_UP))
    clamped_score = max(0, min(100, final_int_score))

    if clamped_score >= RISK_AGGRESSIVE_MIN:
        label = "Aggressive"
    elif clamped_score >= RISK_MODERATE_MIN:
        label = "Moderate"
    else:
        label = "Conservative"

    return RiskScoreResult(
        scope=scope,
        score=clamped_score,
        label=label,
        reason=None,
        total_value=total_value.quantize(Decimal("0.01"), ROUND_HALF_UP),
        factors=factors,
        largest_holding=largest_holding,
        flags=flags,
        methodology_version=RISK_METHODOLOGY_VERSION,
        methodology_note=RISK_METHODOLOGY_NOTE,
        disclaimer=DISCLAIMER,
    )
