"""Pure deduplicated alert event state transition engine."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from app.core.constants import ALERT_RENOTIFY_DAYS

TransitionAction = Literal["skip", "noop", "open", "renotify", "resolve"]


@dataclass(frozen=True)
class OpenEventState:
    """Plain snapshot of an active unresolved alert_events row."""

    opened_at: datetime
    last_notified_at: datetime


@dataclass(frozen=True)
class AlertStateTransition:
    """Deterministic state-machine transition decision for one evaluation cycle."""

    action: TransitionAction
    should_notify: bool
    resolved_at: datetime | None = None
    last_notified_at: datetime | None = None


def transition_alert_state(
    *,
    open_event: OpenEventState | None,
    breached: bool | None,
    now_utc: datetime,
    renotify_days: int = ALERT_RENOTIFY_DAYS,
) -> AlertStateTransition:
    """Compute state transition and notification decision without side effects.

    Rules:
    - breached is None (skipped): state unchanged, no notification.
    - not breached + no open event: nothing.
    - breached + no open event: open event + notify.
    - breached + open event: notify again only once elapsed >= ALERT_RENOTIFY_DAYS.
    - not breached + open event: resolve event (resolved_at = now_utc), no notification.
    """
    if breached is None:
        return AlertStateTransition(action="skip", should_notify=False)

    if not breached:
        if open_event is None:
            return AlertStateTransition(action="noop", should_notify=False)
        return AlertStateTransition(
            action="resolve",
            should_notify=False,
            resolved_at=now_utc,
        )

    # breached is True
    if open_event is None:
        return AlertStateTransition(
            action="open",
            should_notify=True,
            last_notified_at=now_utc,
        )

    cooldown = timedelta(days=renotify_days)
    if (now_utc - open_event.last_notified_at) >= cooldown:
        return AlertStateTransition(
            action="renotify",
            should_notify=True,
            last_notified_at=now_utc,
        )

    return AlertStateTransition(action="noop", should_notify=False)
