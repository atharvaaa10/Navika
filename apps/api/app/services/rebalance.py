"""Pure rebalancing calculation engine.

Computes asset-class level allocation, drift, threshold-filtered buy/sell suggestions,
and drift score.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.core.constants import (
    DISCLAIMER,
    DRIFT_DIVISOR,
    REBALANCE_MIN_AMOUNT,
    REBALANCE_MIN_CLASS_DRIFT_PCT,
)

REBALANCE_METHODOLOGY_VERSION: int = 1


@dataclass(frozen=True)
class RebalanceRow:
    """Row representing asset class current vs target comparison."""

    asset_class: str
    has_target: bool
    current_value: Decimal
    current_pct: Decimal
    target_pct: Decimal
    target_value: Decimal
    difference: Decimal
    class_drift: Decimal
    action: str  # buy, sell, hold
    amount: Decimal | None


@dataclass(frozen=True)
class RebalanceSuggestion:
    """Actionable rebalance suggestion."""

    asset_class: str
    action: str  # buy, sell
    amount: Decimal
    reason: str


@dataclass(frozen=True)
class RebalanceThresholds:
    """Configured thresholds for rebalancing suggestions."""

    min_amount: Decimal = REBALANCE_MIN_AMOUNT
    min_class_drift_pct: Decimal = REBALANCE_MIN_CLASS_DRIFT_PCT


@dataclass(frozen=True)
class RebalanceFlags:
    """Data quality indicators."""

    fallback_positions: int = 0
    stale_positions: int = 0


@dataclass(frozen=True)
class RebalancePlanResult:
    """Complete result of a rebalance plan."""

    total_value: Decimal
    drift_score: Decimal | None
    reason: str | None
    thresholds: RebalanceThresholds
    rows: list[RebalanceRow]
    suggestions: list[RebalanceSuggestion]
    flags: RebalanceFlags
    methodology_version: int
    disclaimer: str


def allocate(positions: Sequence[Any]) -> dict[str, Decimal]:
    """Aggregate open position values by asset class."""
    totals: dict[str, Decimal] = {}
    for p in positions:
        val = getattr(p, "current_value", Decimal("0.00"))
        if val > Decimal("0.00"):
            cls_name = getattr(p, "asset_class", "other").lower()
            totals[cls_name] = totals.get(cls_name, Decimal("0.00")) + val
    return totals


def plan_rebalance(
    allocation: dict[str, Decimal],
    targets: dict[str, Decimal],
    flags: RebalanceFlags | None = None,
) -> RebalancePlanResult:
    """Compute rebalancing rows, drift score, and suggestions.

    Pure mathematical engine:
    - Current allocation sums open positions per asset class.
    - Class held without target is treated as target 0% with has_target = False.
    - Class with target and no holdings has current 0.
    - class_drift = |current_pct - target_pct| (percentage points).
    - drift_score = sum(class_drift) / DRIFT_DIVISOR (quantized 4 decimals).
    - Suggestion requires unrounded |difference| >= 500.00 AND class_drift >= 1.00.
    """
    effective_flags = flags or RebalanceFlags()
    thresholds = RebalanceThresholds()

    if not targets:
        return RebalancePlanResult(
            total_value=Decimal("0.00"),
            drift_score=None,
            reason="NO_TARGETS",
            thresholds=thresholds,
            rows=[],
            suggestions=[],
            flags=effective_flags,
            methodology_version=REBALANCE_METHODOLOGY_VERSION,
            disclaimer=DISCLAIMER,
        )

    # Filter allocation to non-negative values
    active_alloc = {k: v for k, v in allocation.items() if v > Decimal("0.00")}
    total_value = sum(active_alloc.values(), Decimal("0.00"))

    if total_value <= Decimal("0.00"):
        return RebalancePlanResult(
            total_value=Decimal("0.00"),
            drift_score=None,
            reason="NO_HOLDINGS",
            thresholds=thresholds,
            rows=[],
            suggestions=[],
            flags=effective_flags,
            methodology_version=REBALANCE_METHODOLOGY_VERSION,
            disclaimer=DISCLAIMER,
        )

    # Union of all classes held and classes targeted
    all_classes = sorted(set(active_alloc.keys()) | set(targets.keys()))

    rows: list[RebalanceRow] = []
    suggestions: list[RebalanceSuggestion] = []
    total_class_drift = Decimal("0.00")

    for ac in all_classes:
        curr_val = active_alloc.get(ac, Decimal("0.00"))
        # Unrounded percentage for math checks
        curr_pct = (curr_val / total_value) * Decimal("100")
        has_tgt = ac in targets
        tgt_pct = targets.get(ac, Decimal("0.00"))

        tgt_val = (tgt_pct / Decimal("100")) * total_value
        diff = tgt_val - curr_val
        class_drift = abs(curr_pct - tgt_pct)
        total_class_drift += class_drift

        # Check threshold inclusion (inclusive, unrounded)
        if abs(diff) >= REBALANCE_MIN_AMOUNT and class_drift >= REBALANCE_MIN_CLASS_DRIFT_PCT:
            if diff > Decimal("0.00"):
                action = "buy"
                amt = diff.quantize(Decimal("0.01"), ROUND_HALF_UP)
            else:
                action = "sell"
                amt = (-diff).quantize(Decimal("0.01"), ROUND_HALF_UP)
        else:
            action = "hold"
            amt = None

        curr_pct_rounded = curr_pct.quantize(Decimal("0.01"), ROUND_HALF_UP)
        tgt_pct_rounded = tgt_pct.quantize(Decimal("0.01"), ROUND_HALF_UP)

        row = RebalanceRow(
            asset_class=ac,
            has_target=has_tgt,
            current_value=curr_val.quantize(Decimal("0.01"), ROUND_HALF_UP),
            current_pct=curr_pct_rounded,
            target_pct=tgt_pct_rounded,
            target_value=tgt_val.quantize(Decimal("0.01"), ROUND_HALF_UP),
            difference=diff.quantize(Decimal("0.01"), ROUND_HALF_UP),
            class_drift=class_drift.quantize(Decimal("0.01"), ROUND_HALF_UP),
            action=action,
            amount=amt,
        )
        rows.append(row)

        if action in ("buy", "sell") and amt is not None:
            sug_reason = f"Target {tgt_pct_rounded:.2f}% vs current {curr_pct_rounded:.2f}%"
            suggestions.append(
                RebalanceSuggestion(
                    asset_class=ac,
                    action=action,
                    amount=amt,
                    reason=sug_reason,
                )
            )

    # Sort suggestions: amount descending, then asset_class ascending
    suggestions.sort(key=lambda s: (-s.amount, s.asset_class))

    # drift_score = sum of class_drift over the union of classes / DRIFT_DIVISOR
    drift_score = (total_class_drift / DRIFT_DIVISOR).quantize(Decimal("0.0001"), ROUND_HALF_UP)

    return RebalancePlanResult(
        total_value=total_value.quantize(Decimal("0.01"), ROUND_HALF_UP),
        drift_score=drift_score,
        reason=None,
        thresholds=thresholds,
        rows=rows,
        suggestions=suggestions,
        flags=effective_flags,
        methodology_version=REBALANCE_METHODOLOGY_VERSION,
        disclaimer=DISCLAIMER,
    )
