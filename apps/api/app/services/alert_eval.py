"""Pure alert rule evaluators over Phase 6 & Phase 10 engine outputs."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.core.constants import (
    ALERT_DRIFT_HYSTERESIS,
    ALERT_NOTIFICATION_BODY_MAX,
    ALERT_NOTIFICATION_TITLE_MAX,
)

PCT_QUANT = Decimal("0.01")


@dataclass(frozen=True)
class AlertEvalOutcome:
    """Result of evaluating a single alert rule against current deterministic metrics.

    breached=None indicates the rule evaluation was skipped (e.g. missing targets/holdings),
    and no state transition should occur.
    """

    breached: bool | None
    severity: str  # "info" | "warning"
    title: str
    message: str
    last_value: str | None
    details: dict[str, Any]


def _clamp(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


def evaluate_drift_above(
    *,
    portfolio_name: str,
    threshold_pct: Decimal,
    drift_score: Decimal | None,
    rebalance_reason: str | None,
    has_open_event: bool,
) -> AlertEvalOutcome:
    """Evaluate DRIFT_ABOVE with 0.50 percentage-point hysteresis when already open."""
    if rebalance_reason in ("NO_TARGETS", "NO_HOLDINGS") or drift_score is None:
        return AlertEvalOutcome(
            breached=None,
            severity="info",
            title=_clamp(f"Drift check skipped: {portfolio_name}", ALERT_NOTIFICATION_TITLE_MAX),
            message=_clamp(
                f"Portfolio '{portfolio_name}' drift evaluation skipped ({rebalance_reason or 'no data'}).",
                ALERT_NOTIFICATION_BODY_MAX,
            ),
            last_value=None,
            details={"reason": rebalance_reason or "NO_DATA"},
        )

    threshold_q = threshold_pct.quantize(PCT_QUANT, rounding=ROUND_HALF_UP)
    drift_q = drift_score.quantize(PCT_QUANT, rounding=ROUND_HALF_UP)
    clear_cutoff = threshold_pct - ALERT_DRIFT_HYSTERESIS

    if has_open_event:
        breached = drift_score >= clear_cutoff
    else:
        breached = drift_score >= threshold_pct

    details: dict[str, Any] = {
        "drift_score": str(drift_q),
        "threshold_pct": str(threshold_q),
        "clear_below_pct": str(clear_cutoff.quantize(PCT_QUANT, rounding=ROUND_HALF_UP)),
    }
    return AlertEvalOutcome(
        breached=breached,
        severity="warning",
        title=_clamp(f"Portfolio drift above {threshold_q}%", ALERT_NOTIFICATION_TITLE_MAX),
        message=_clamp(
            f"Portfolio '{portfolio_name}' drift is {drift_q}%, above your {threshold_q}% threshold.",
            ALERT_NOTIFICATION_BODY_MAX,
        ),
        last_value=str(drift_score),
        details=details,
    )


def evaluate_sip_delayed(
    *,
    portfolio_name: str,
    pending_delayed_total: int,
    delayed_sips_count: int = 0,
) -> AlertEvalOutcome:
    """Evaluate SIP_DELAYED; user-skipped installments are never counted in pending_delayed."""
    breached = pending_delayed_total > 0
    return AlertEvalOutcome(
        breached=breached,
        severity="warning",
        title=_clamp(f"Delayed SIP installments in {portfolio_name}", ALERT_NOTIFICATION_TITLE_MAX),
        message=_clamp(
            f"Portfolio '{portfolio_name}' has {pending_delayed_total} delayed SIP installment(s) beyond the grace period.",
            ALERT_NOTIFICATION_BODY_MAX,
        ),
        last_value=str(pending_delayed_total),
        details={
            "pending_delayed": pending_delayed_total,
            "delayed_sips_count": delayed_sips_count,
        },
    )


def evaluate_goal_off_track(
    *,
    goal_name: str,
    goal_status: str,
) -> AlertEvalOutcome:
    """Evaluate GOAL_OFF_TRACK; triggers on off_track/past_due and clears on on_track/achieved."""
    normalized = (goal_status or "").strip().lower()
    if normalized in ("off_track", "past_due"):
        breached: bool | None = True
        readable = "Past Due" if normalized == "past_due" else "Off Track"
    elif normalized in ("on_track", "achieved"):
        breached = False
        readable = "Achieved" if normalized == "achieved" else "On Track"
    else:
        breached = None
        readable = normalized or "Unknown"

    return AlertEvalOutcome(
        breached=breached,
        severity="warning",
        title=_clamp(f"Goal '{goal_name}' is {readable}", ALERT_NOTIFICATION_TITLE_MAX),
        message=_clamp(
            f"Financial goal '{goal_name}' status is {readable}. Review monthly contributions or target date.",
            ALERT_NOTIFICATION_BODY_MAX,
        ),
        last_value=normalized or None,
        details={"status": normalized},
    )
