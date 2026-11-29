"""Application service for Phase 11 alert rule CRUD, evaluation, notifications, and deliveries."""

import json
import math
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.constants import (
    ALERT_DELIVERY_MAX_ATTEMPTS,
    ALERT_DRIFT_THRESHOLD_MAX,
    ALERT_DRIFT_THRESHOLD_MIN,
    ALERT_EMAILS_PER_USER_PER_DAY,
    ALERT_RULE_TYPES,
    MAX_ALERT_RULES_PER_USER,
    MAX_NOTIFICATIONS_PER_USER,
    MAX_WEBHOOKS_PER_USER,
)
from app.core.errors import (
    AlertRuleDuplicateError,
    AlertRuleInvalidError,
    AlertRuleLimitReachedError,
    AlertRuleNotFoundError,
    ChannelLimitReachedError,
    ChannelNotFoundError,
    EmailNotConfiguredError,
    GoalNotFoundError,
    NotificationNotFoundError,
    PortfolioNotFoundError,
)
from app.core.logging import get_logger
from app.models.alert import AlertChannel, AlertEvent, AlertRule, NotificationDelivery
from app.repositories.alerts import AlertRepository
from app.repositories.goals import GoalRepository
from app.repositories.portfolios import PortfolioRepository
from app.repositories.sips import SipRepository
from app.repositories.valuation import ValuationRepository
from app.schemas.alerts import (
    AlertChannelItemSchema,
    AlertChannelsListResponse,
    AlertRuleItemSchema,
    AlertRulesListResponse,
    AlertsStatusResponse,
    CreateAlertChannelRequest,
    CreateAlertChannelResponse,
    CreateAlertRuleRequest,
    DeleteAlertChannelResponse,
    DeleteAlertRuleResponse,
    DeleteNotificationResponse,
    DeliverySummarySchema,
    EvaluateAlertsResponse,
    MarkAllReadResponse,
    NotificationItemSchema,
    NotificationsListResponse,
    RotateSecretResponse,
    TestChannelResponse,
    UnreadCountResponse,
    UpdateAlertChannelRequest,
    UpdateAlertRuleRequest,
)
from app.services.alert_eval import (
    AlertEvalOutcome,
    evaluate_drift_above,
    evaluate_goal_off_track,
    evaluate_sip_delayed,
)
from app.services.alert_state import OpenEventState, transition_alert_state
from app.services.email_sender import EmailPayload, EmailSender, build_email_sender
from app.services.goal_service import GoalService
from app.services.rebalance import RebalanceFlags, allocate, plan_rebalance
from app.services.risk import RiskInputPosition
from app.services.sip_health import (
    SipHealthInput,
    SipInstallmentHealthInput,
    evaluate_portfolio_sip_health,
)
from app.services.valuation import FundInfo, compute_portfolio_valuation
from app.services.webhook import (
    ResolverFn,
    derive_channel_secret,
    get_retry_delay_seconds,
    post_signed_webhook,
    validate_webhook_url,
)

KOLKATA_TZ = ZoneInfo("Asia/Kolkata")
logger = get_logger("services.alerts")


def _extract_host(url: str | None) -> str | None:
    if not url:
        return None
    from urllib.parse import urlsplit

    return (urlsplit(url).hostname or "").lower() or None


def _validate_threshold(val: Decimal | None) -> Decimal:
    if val is None:
        raise AlertRuleInvalidError("threshold_pct is required for DRIFT_ABOVE rules.")
    if not val.is_finite() or math.isnan(float(val)) or math.isinf(float(val)):
        raise AlertRuleInvalidError("threshold_pct must be a finite number.")
    exp = val.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        raise AlertRuleInvalidError("threshold_pct can have at most 2 decimal places.")
    if val < ALERT_DRIFT_THRESHOLD_MIN or val > ALERT_DRIFT_THRESHOLD_MAX:
        raise AlertRuleInvalidError(
            f"threshold_pct must be between {ALERT_DRIFT_THRESHOLD_MIN} and {ALERT_DRIFT_THRESHOLD_MAX}."
        )
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _to_fund_info(fund: Any) -> FundInfo:
    return FundInfo(
        id=fund.id,
        scheme_code=fund.scheme_code,
        name=fund.name,
        amc=fund.amc,
        asset_class=fund.asset_class,
        sub_category=fund.sub_category,
        plan_type=fund.plan_type,
        option_type=fund.option_type,
        latest_nav=fund.latest_nav,
        latest_nav_date=fund.latest_nav_date,
    )


def _rule_to_schema(rule: AlertRule, open_ev: AlertEvent | None) -> AlertRuleItemSchema:
    return AlertRuleItemSchema(
        id=str(rule.id),
        rule_type=rule.rule_type,  # type: ignore[arg-type]
        portfolio_id=str(rule.portfolio_id) if rule.portfolio_id else None,
        portfolio_name=rule.portfolio.name if rule.portfolio else None,
        goal_id=str(rule.goal_id) if rule.goal_id else None,
        goal_name=rule.goal.name if rule.goal else None,
        threshold_pct=str(rule.threshold_pct) if rule.threshold_pct is not None else None,
        enabled=rule.enabled,
        has_open_event=open_ev is not None,
        last_evaluated_at=rule.last_evaluated_at.isoformat() if rule.last_evaluated_at else None,
        last_value=open_ev.last_value if open_ev else None,
        created_at=rule.created_at.isoformat(),
        updated_at=rule.updated_at.isoformat(),
    )


def _channel_to_schema(
    ch: AlertChannel, deliveries: list[NotificationDelivery] | None = None
) -> AlertChannelItemSchema:
    return AlertChannelItemSchema(
        id=str(ch.id),
        kind=ch.kind,  # type: ignore[arg-type]
        url_host=_extract_host(ch.url),
        url=ch.url,
        secret_version=ch.secret_version,
        enabled=ch.enabled,
        created_at=ch.created_at.isoformat(),
        updated_at=ch.updated_at.isoformat(),
        recent_deliveries=[
            DeliverySummarySchema(
                id=str(d.id),
                status=d.status,  # type: ignore[arg-type]
                attempts=d.attempts,
                last_status_code=d.last_status_code,
                last_error=d.last_error,
                created_at=d.created_at.isoformat(),
            )
            for d in (deliveries or [])
        ],
    )


class AlertService:
    """Orchestration for rules CRUD, evaluation, notifications, channels, and deliveries."""

    # --- Rules CRUD ---

    @staticmethod
    async def list_rules(session: AsyncSession, user_id: UUID) -> AlertRulesListResponse:
        rules = await AlertRepository.list_rules_by_user(session, user_id)
        open_map = await AlertRepository.get_open_events_by_rule_ids(session, [r.id for r in rules])
        return AlertRulesListResponse(
            items=[_rule_to_schema(r, open_map.get(r.id)) for r in rules],
            max_rules=MAX_ALERT_RULES_PER_USER,
        )

    @staticmethod
    async def create_rule(
        session: AsyncSession, *, user_id: UUID, payload: CreateAlertRuleRequest
    ) -> AlertRuleItemSchema:
        if payload.rule_type not in ALERT_RULE_TYPES:
            raise AlertRuleInvalidError(f"Unsupported rule_type {payload.rule_type!r}.")

        count = await AlertRepository.count_rules_by_user(session, user_id)
        if count >= MAX_ALERT_RULES_PER_USER:
            raise AlertRuleLimitReachedError(
                f"Maximum limit of {MAX_ALERT_RULES_PER_USER} alert rules reached."
            )

        portfolio_id: UUID | None = None
        goal_id: UUID | None = None
        threshold: Decimal | None = None

        if payload.rule_type in ("DRIFT_ABOVE", "SIP_DELAYED"):
            if payload.portfolio_id is None or payload.goal_id is not None:
                raise AlertRuleInvalidError(
                    f"{payload.rule_type} rules require portfolio_id and must omit goal_id."
                )
            portfolio = await PortfolioRepository.get_by_id(session, payload.portfolio_id, user_id)
            if portfolio is None:
                raise PortfolioNotFoundError("Portfolio not found")
            portfolio_id = portfolio.id
            if payload.rule_type == "DRIFT_ABOVE":
                threshold = _validate_threshold(payload.threshold_pct)
            elif payload.threshold_pct is not None:
                raise AlertRuleInvalidError("threshold_pct is only valid for DRIFT_ABOVE rules.")
        else:
            if payload.goal_id is None or payload.portfolio_id is not None:
                raise AlertRuleInvalidError(
                    "GOAL_OFF_TRACK rules require goal_id and must omit portfolio_id."
                )
            goal_repo = GoalRepository(session)
            goal = await goal_repo.get_goal(payload.goal_id, user_id)
            if goal is None:
                raise GoalNotFoundError("Goal not found")
            goal_id = goal.id
            if payload.threshold_pct is not None:
                raise AlertRuleInvalidError("threshold_pct is only valid for DRIFT_ABOVE rules.")

        try:
            rule = await AlertRepository.create_rule(
                session,
                user_id=user_id,
                rule_type=payload.rule_type,
                portfolio_id=portfolio_id,
                goal_id=goal_id,
                threshold_pct=threshold,
                enabled=payload.enabled,
            )
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise AlertRuleDuplicateError(
                "An alert rule of this type already exists for that target."
            ) from exc

        loaded = await AlertRepository.get_rule(session, rule.id, user_id)
        if loaded is None:
            raise AlertRuleNotFoundError()
        return _rule_to_schema(loaded, None)

    @staticmethod
    async def update_rule(
        session: AsyncSession,
        *,
        user_id: UUID,
        rule_id: UUID,
        payload: UpdateAlertRuleRequest,
        now_utc: datetime,
    ) -> AlertRuleItemSchema:
        rule = await AlertRepository.get_rule(session, rule_id, user_id)
        if rule is None:
            raise AlertRuleNotFoundError()

        if payload.threshold_pct is not None:
            if rule.rule_type != "DRIFT_ABOVE":
                raise AlertRuleInvalidError(
                    "threshold_pct can only be modified on DRIFT_ABOVE rules."
                )
            rule.threshold_pct = _validate_threshold(payload.threshold_pct)

        if payload.enabled is not None:
            rule.enabled = payload.enabled

        rule.updated_at = now_utc
        await session.commit()
        loaded = await AlertRepository.get_rule(session, rule.id, user_id)
        if loaded is None:
            raise AlertRuleNotFoundError()
        open_map = await AlertRepository.get_open_events_by_rule_ids(session, [loaded.id])
        return _rule_to_schema(loaded, open_map.get(loaded.id))

    @staticmethod
    async def delete_rule(
        session: AsyncSession, *, user_id: UUID, rule_id: UUID
    ) -> DeleteAlertRuleResponse:
        deleted = await AlertRepository.delete_rule(session, rule_id, user_id)
        if not deleted:
            raise AlertRuleNotFoundError()
        await session.commit()
        return DeleteAlertRuleResponse(id=str(rule_id), deleted=True)

    # --- Notifications ---

    @staticmethod
    async def list_notifications(
        session: AsyncSession,
        *,
        user_id: UUID,
        limit: int,
        offset: int = 0,
        unread_only: bool = False,
    ) -> NotificationsListResponse:
        rows, has_more = await AlertRepository.list_notifications(
            session,
            user_id=user_id,
            limit=limit,
            offset=offset,
            unread_only=unread_only,
        )
        return NotificationsListResponse(
            items=[
                NotificationItemSchema(
                    id=str(n.id),
                    event_id=str(n.event_id) if n.event_id else None,
                    title=n.title,
                    body=n.body,
                    severity=n.severity,  # type: ignore[arg-type]
                    read_at=n.read_at.isoformat() if n.read_at else None,
                    created_at=n.created_at.isoformat(),
                )
                for n in rows
            ],
            has_more=has_more,
        )

    @staticmethod
    async def unread_count(session: AsyncSession, *, user_id: UUID) -> UnreadCountResponse:
        cnt = await AlertRepository.count_unread_notifications(session, user_id)
        return UnreadCountResponse(unread_count=cnt)

    @staticmethod
    async def mark_read(
        session: AsyncSession, *, user_id: UUID, notification_id: UUID, now_utc: datetime
    ) -> NotificationItemSchema:
        n = await AlertRepository.mark_notification_read(
            session, notification_id=notification_id, user_id=user_id, read_at=now_utc
        )
        if n is None:
            raise NotificationNotFoundError()
        await session.commit()
        return NotificationItemSchema(
            id=str(n.id),
            event_id=str(n.event_id) if n.event_id else None,
            title=n.title,
            body=n.body,
            severity=n.severity,  # type: ignore[arg-type]
            read_at=n.read_at.isoformat() if n.read_at else None,
            created_at=n.created_at.isoformat(),
        )

    @staticmethod
    async def mark_all_read(
        session: AsyncSession, *, user_id: UUID, now_utc: datetime
    ) -> MarkAllReadResponse:
        count = await AlertRepository.mark_all_notifications_read(
            session, user_id=user_id, read_at=now_utc
        )
        await session.commit()
        return MarkAllReadResponse(marked_count=count)

    @staticmethod
    async def delete_notification(
        session: AsyncSession, *, user_id: UUID, notification_id: UUID
    ) -> DeleteNotificationResponse:
        deleted = await AlertRepository.delete_notification(
            session, notification_id=notification_id, user_id=user_id
        )
        if not deleted:
            raise NotificationNotFoundError()
        await session.commit()
        return DeleteNotificationResponse(id=str(notification_id), deleted=True)

    # --- Channels & Status ---

    @staticmethod
    async def list_channels(
        session: AsyncSession, *, user_id: UUID, account_email: str, settings: Settings
    ) -> AlertChannelsListResponse:
        channels = await AlertRepository.list_channels_by_user(session, user_id)
        deliveries = await AlertRepository.list_latest_deliveries_by_channel_ids(
            session, [c.id for c in channels]
        )
        return AlertChannelsListResponse(
            items=[_channel_to_schema(c, deliveries.get(c.id)) for c in channels],
            email_configured=settings.email_configured,
            account_email=account_email,
            max_webhooks=MAX_WEBHOOKS_PER_USER,
        )

    @staticmethod
    async def create_channel(
        session: AsyncSession,
        *,
        user_id: UUID,
        payload: CreateAlertChannelRequest,
        settings: Settings,
        resolver: ResolverFn | None = None,
    ) -> CreateAlertChannelResponse:
        if payload.kind == "email":
            if not settings.email_configured:
                raise EmailNotConfiguredError()
            existing = await AlertRepository.get_email_channel(session, user_id)
            if existing is not None:
                existing.enabled = payload.enabled
                await session.commit()
                await session.refresh(existing)
                return CreateAlertChannelResponse(
                    channel=_channel_to_schema(existing), signing_secret=None
                )
            ch = await AlertRepository.create_channel(
                session, user_id=user_id, kind="email", url=None, enabled=payload.enabled
            )
            await session.commit()
            await session.refresh(ch)
            return CreateAlertChannelResponse(channel=_channel_to_schema(ch), signing_secret=None)

        # Webhook channel
        if not payload.url:
            raise AlertRuleInvalidError("url is required for webhook channels.")
        validated = validate_webhook_url(
            payload.url,
            environment=settings.ENVIRONMENT,
            resolver=resolver,
        )
        wh_count = await AlertRepository.count_webhooks_by_user(session, user_id)
        if wh_count >= MAX_WEBHOOKS_PER_USER:
            raise ChannelLimitReachedError(
                f"Maximum limit of {MAX_WEBHOOKS_PER_USER} webhook channels reached."
            )
        ch = await AlertRepository.create_channel(
            session,
            user_id=user_id,
            kind="webhook",
            url=validated.normalized_url,
            enabled=payload.enabled,
        )
        await session.commit()
        await session.refresh(ch)
        secret = derive_channel_secret(settings.WEBHOOK_SIGNING_KEY, ch.id, ch.secret_version)
        logger.info("webhook_channel_created", channel_id=str(ch.id), host=validated.host)
        return CreateAlertChannelResponse(channel=_channel_to_schema(ch), signing_secret=secret)

    @staticmethod
    async def update_channel(
        session: AsyncSession,
        *,
        user_id: UUID,
        channel_id: UUID,
        payload: UpdateAlertChannelRequest,
        settings: Settings,
        now_utc: datetime,
    ) -> AlertChannelItemSchema:
        ch = await AlertRepository.get_channel(session, channel_id, user_id)
        if ch is None:
            raise ChannelNotFoundError()
        if ch.kind == "email" and payload.enabled and not settings.email_configured:
            raise EmailNotConfiguredError()
        ch.enabled = payload.enabled
        ch.updated_at = now_utc
        await session.commit()
        await session.refresh(ch)
        deliveries = await AlertRepository.list_latest_deliveries_by_channel_ids(session, [ch.id])
        return _channel_to_schema(ch, deliveries.get(ch.id))

    @staticmethod
    async def delete_channel(
        session: AsyncSession, *, user_id: UUID, channel_id: UUID
    ) -> DeleteAlertChannelResponse:
        deleted = await AlertRepository.delete_channel(session, channel_id, user_id)
        if not deleted:
            raise ChannelNotFoundError()
        await session.commit()
        return DeleteAlertChannelResponse(id=str(channel_id), deleted=True)

    @staticmethod
    async def rotate_webhook_secret(
        session: AsyncSession,
        *,
        user_id: UUID,
        channel_id: UUID,
        settings: Settings,
        now_utc: datetime,
    ) -> RotateSecretResponse:
        ch = await AlertRepository.get_channel(session, channel_id, user_id)
        if ch is None or ch.kind != "webhook":
            raise ChannelNotFoundError("Webhook channel not found")
        ch.secret_version += 1
        ch.updated_at = now_utc
        await session.commit()
        secret = derive_channel_secret(settings.WEBHOOK_SIGNING_KEY, ch.id, ch.secret_version)
        logger.info(
            "webhook_secret_rotated",
            channel_id=str(ch.id),
            secret_version=ch.secret_version,
            host=_extract_host(ch.url),
        )
        return RotateSecretResponse(
            channel_id=str(ch.id),
            secret_version=ch.secret_version,
            signing_secret=secret,
        )

    @staticmethod
    async def get_status(
        session: AsyncSession, *, user_id: UUID, settings: Settings
    ) -> AlertsStatusResponse:
        channels = await AlertRepository.list_channels_by_user(session, user_id)
        email_ch = next((c for c in channels if c.kind == "email"), None)
        webhooks_count = sum(1 for c in channels if c.kind == "webhook")
        rules_count = await AlertRepository.count_rules_by_user(session, user_id)
        unread = await AlertRepository.count_unread_notifications(session, user_id)
        last_eval = await AlertRepository.get_last_evaluation_time(session, user_id)
        return AlertsStatusResponse(
            email_configured=settings.email_configured,
            email_enabled=bool(email_ch and email_ch.enabled and settings.email_configured),
            webhooks_count=webhooks_count,
            max_webhooks=MAX_WEBHOOKS_PER_USER,
            rules_count=rules_count,
            max_rules=MAX_ALERT_RULES_PER_USER,
            unread_count=unread,
            last_evaluated_at=last_eval.isoformat() if last_eval else None,
        )

    # --- Evaluation Pipeline (Bounded Queries Per User) ---

    @staticmethod
    async def evaluate_user_alerts(
        session: AsyncSession,
        *,
        user_id: UUID,
        now_utc: datetime,
        settings: Settings,
        enqueue_delivery: bool = True,
    ) -> tuple[EvaluateAlertsResponse, list[UUID]]:
        """Evaluate all enabled rules for one user with O(1) bounded queries."""
        rules = await AlertRepository.list_enabled_rules_by_user(session, user_id)
        if not rules:
            return (
                EvaluateAlertsResponse(
                    evaluated_rules=0,
                    opened_events=0,
                    renotified_events=0,
                    resolved_events=0,
                    notifications_created=0,
                    deliveries_enqueued=0,
                    skipped_rules=0,
                ),
                [],
            )

        rule_ids = [r.id for r in rules]
        open_events = await AlertRepository.get_open_events_by_rule_ids(session, rule_ids)
        channels = [
            ch for ch in await AlertRepository.list_channels_by_user(session, user_id) if ch.enabled
        ]

        today_ist = now_utc.astimezone(KOLKATA_TZ).date()
        ist_midnight_utc = datetime(
            today_ist.year, today_ist.month, today_ist.day, 0, 0, 0, tzinfo=KOLKATA_TZ
        ).astimezone(UTC)

        drift_pids = list(
            {r.portfolio_id for r in rules if r.rule_type == "DRIFT_ABOVE" and r.portfolio_id}
        )
        sip_pids = list(
            {r.portfolio_id for r in rules if r.rule_type == "SIP_DELAYED" and r.portfolio_id}
        )
        has_goal_rules = any(r.rule_type == "GOAL_OFF_TRACK" for r in rules)

        # Batch load DRIFT_ABOVE inputs
        drift_outcomes: dict[UUID, tuple[str, Decimal | None, str | None]] = {}
        if drift_pids:
            portfolios = await PortfolioRepository.list_by_user(session, user_id, load_targets=True)
            p_map = {p.id: p for p in portfolios if p.id in set(drift_pids)}
            all_txns = await ValuationRepository.list_transactions_for_portfolios(
                session, list(p_map.keys())
            )
            txns_by_p: dict[UUID, list[Any]] = {pid: [] for pid in p_map}
            for txn in all_txns:
                txns_by_p.setdefault(txn.portfolio_id, []).append(txn)

            for pid, p_obj in p_map.items():
                p_txns = txns_by_p.get(pid, [])
                funds_by_id = {
                    t.fund_id: _to_fund_info(t.fund) for t in p_txns if t.fund is not None
                }
                val_res = compute_portfolio_valuation(
                    transactions=p_txns, funds_by_id=funds_by_id, today_ist=today_ist
                )
                positions = [
                    RiskInputPosition(
                        scheme_code=it.fund.scheme_code,
                        name=it.fund.name,
                        asset_class=it.fund.asset_class,
                        sub_category=it.fund.sub_category,
                        current_value=it.current_value,
                        nav_source=it.nav_source,
                        is_stale=it.is_stale,
                    )
                    for it in val_res.items
                ]
                targets_map = {t.asset_class.lower(): t.target_pct for t in p_obj.targets}
                flags = RebalanceFlags(
                    fallback_positions=sum(
                        1 for it in val_res.items if it.nav_source == "fallback_cost"
                    ),
                    stale_positions=sum(1 for it in val_res.items if it.is_stale),
                )
                plan = plan_rebalance(allocate(positions), targets_map, flags)
                drift_outcomes[pid] = (p_obj.name, plan.drift_score, plan.reason)

        # Batch load SIP_DELAYED inputs
        sip_outcomes: dict[UUID, tuple[str, int, int]] = {}
        if sip_pids:
            sips_by_p = await AlertRepository.list_sips_for_portfolios(session, sip_pids)
            all_sips = [s for slist in sips_by_p.values() for s in slist]
            inst_by_sip = await SipRepository.list_installments_for_sips(
                session, [s.id for s in all_sips]
            )
            for pid in sip_pids:
                p_sips = sips_by_p.get(pid, [])
                pname = ""
                if not p_sips:
                    # Fallback portfolio name if needed without per-rule queries
                    pname = "Portfolio"
                sip_inputs: list[SipHealthInput] = []
                for sip in p_sips:
                    if sip.portfolio is not None and not pname:
                        pname = sip.portfolio.name
                    fname = sip.fund.name if sip.fund else f"Scheme {sip.fund_id}"
                    scode = sip.fund.scheme_code if sip.fund else 0
                    inst_inputs = [
                        SipInstallmentHealthInput(
                            due_date=inst.due_date,
                            status=inst.status,
                            executed_amount=txn.amount if txn else Decimal("0.00"),
                            executed_units=txn.units if txn else Decimal("0.0000"),
                        )
                        for inst, txn in inst_by_sip.get(sip.id, [])
                    ]
                    sip_inputs.append(
                        SipHealthInput(
                            sip_id=sip.id,
                            scheme_code=scode,
                            fund_name=fname,
                            amount=sip.amount,
                            day_of_month=sip.day_of_month,
                            start_date=sip.start_date,
                            end_date=sip.end_date,
                            step_up_percent=sip.step_up_percent,
                            pauses=list(sip.pauses),
                            installments=inst_inputs,
                        )
                    )
                summary, items = evaluate_portfolio_sip_health(sip_inputs, today_ist=today_ist)
                delayed_sips_count = sum(1 for it in items if it.pending_delayed > 0)
                sip_outcomes[pid] = (pname, summary.pending_delayed, delayed_sips_count)

        # Batch load GOAL_OFF_TRACK inputs
        goals_by_id: dict[str, dict[str, Any]] = {}
        if has_goal_rules:
            goal_svc = GoalService(session, clock=lambda: now_utc)
            for g in await goal_svc.list_goals(user_id):
                goals_by_id[str(g["id"])] = g

        # Track email quota for this user today
        email_used_today = 0
        if any(ch.kind == "email" for ch in channels):
            email_used_today = await AlertRepository.count_email_deliveries_since(
                session, user_id=user_id, since_utc=ist_midnight_utc
            )

        opened = 0
        renotified = 0
        resolved = 0
        skipped = 0
        notifications_created = 0
        pending_delivery_ids: list[UUID] = []

        for rule in rules:
            open_ev = open_events.get(rule.id)
            outcome: AlertEvalOutcome
            if rule.rule_type == "DRIFT_ABOVE" and rule.portfolio_id is not None:
                pname = rule.portfolio.name if rule.portfolio else "Portfolio"
                pname_loaded, d_score, d_reason = drift_outcomes.get(
                    rule.portfolio_id, (pname, None, "NO_HOLDINGS")
                )
                outcome = evaluate_drift_above(
                    portfolio_name=pname_loaded or pname,
                    threshold_pct=rule.threshold_pct or Decimal("5.00"),
                    drift_score=d_score,
                    rebalance_reason=d_reason,
                    has_open_event=open_ev is not None,
                )
            elif rule.rule_type == "SIP_DELAYED" and rule.portfolio_id is not None:
                pname = rule.portfolio.name if rule.portfolio else "Portfolio"
                _, p_delayed, d_count = sip_outcomes.get(rule.portfolio_id, (pname, 0, 0))
                outcome = evaluate_sip_delayed(
                    portfolio_name=pname,
                    pending_delayed_total=p_delayed,
                    delayed_sips_count=d_count,
                )
            elif rule.rule_type == "GOAL_OFF_TRACK" and rule.goal_id is not None:
                g_detail = goals_by_id.get(str(rule.goal_id))
                g_name = rule.goal.name if rule.goal else "Goal"
                if g_detail is None:
                    outcome = AlertEvalOutcome(
                        breached=None,
                        severity="info",
                        title=f"Goal check skipped: {g_name}"[:120],
                        message=f"Goal '{g_name}' evaluation skipped.",
                        last_value=None,
                        details={},
                    )
                else:
                    outcome = evaluate_goal_off_track(
                        goal_name=str(g_detail["name"]),
                        goal_status=str(g_detail["status"]),
                    )
            else:
                skipped += 1
                continue

            open_snapshot = (
                OpenEventState(
                    opened_at=open_ev.opened_at, last_notified_at=open_ev.last_notified_at
                )
                if open_ev is not None
                else None
            )
            tr = transition_alert_state(
                open_event=open_snapshot,
                breached=outcome.breached,
                now_utc=now_utc,
            )

            if tr.action == "skip":
                skipped += 1
                continue

            notify_event_id: UUID | None = None
            if tr.action == "open":
                inserted = await AlertRepository.try_open_event(
                    session, rule_id=rule.id, now_utc=now_utc, last_value=outcome.last_value
                )
                if inserted is not None:
                    opened += 1
                    notify_event_id = inserted.id
            elif tr.action == "renotify" and open_ev is not None:
                won = await AlertRepository.update_open_event_renotify(
                    session,
                    event_id=open_ev.id,
                    previous_notified_at=open_ev.last_notified_at,
                    now_utc=now_utc,
                    last_value=outcome.last_value,
                )
                if won:
                    renotified += 1
                    notify_event_id = open_ev.id
            elif tr.action == "resolve" and open_ev is not None and tr.resolved_at is not None:
                await AlertRepository.resolve_open_event(
                    session,
                    event_id=open_ev.id,
                    resolved_at=tr.resolved_at,
                    last_value=outcome.last_value,
                )
                resolved += 1
            elif tr.action == "noop" and open_ev is not None:
                await AlertRepository.update_open_event_last_value(
                    session, event_id=open_ev.id, last_value=outcome.last_value
                )

            if notify_event_id is not None:
                notif = await AlertRepository.create_notification(
                    session,
                    user_id=user_id,
                    event_id=notify_event_id,
                    title=outcome.title,
                    body=outcome.message,
                    severity=outcome.severity,
                    created_at=now_utc,
                )
                notifications_created += 1

                for ch in channels:
                    if ch.kind == "email":
                        if not settings.email_configured:
                            continue
                        if email_used_today >= ALERT_EMAILS_PER_USER_PER_DAY:
                            await AlertRepository.create_delivery(
                                session,
                                notification_id=notif.id,
                                channel_id=ch.id,
                                status="suppressed",
                                attempts=0,
                                last_error="daily_email_cap_reached",
                            )
                            continue
                        email_used_today += 1
                        d = await AlertRepository.create_delivery(
                            session,
                            notification_id=notif.id,
                            channel_id=ch.id,
                            status="pending",
                            attempts=0,
                        )
                        pending_delivery_ids.append(d.id)
                    else:
                        d = await AlertRepository.create_delivery(
                            session,
                            notification_id=notif.id,
                            channel_id=ch.id,
                            status="pending",
                            attempts=0,
                        )
                        pending_delivery_ids.append(d.id)

        await AlertRepository.touch_rules_evaluated(session, rule_ids, now_utc)
        if notifications_created > 0:
            await AlertRepository.prune_notifications(
                session, user_id, keep_max=MAX_NOTIFICATIONS_PER_USER
            )

        await session.commit()

        if enqueue_delivery and pending_delivery_ids:
            from app.workers.tasks import deliver_notification_delivery

            for d_id in pending_delivery_ids:
                try:
                    deliver_notification_delivery.delay(str(d_id))
                except Exception as exc:
                    logger.warning(
                        "delivery_enqueue_failed",
                        delivery_id=str(d_id),
                        error_type=type(exc).__name__,
                    )

        return (
            EvaluateAlertsResponse(
                evaluated_rules=len(rules),
                opened_events=opened,
                renotified_events=renotified,
                resolved_events=resolved,
                notifications_created=notifications_created,
                deliveries_enqueued=len(pending_delivery_ids),
                skipped_rules=skipped,
            ),
            pending_delivery_ids,
        )

    # --- Delivery Execution (Shared Between Celery Worker & Test Channel) ---

    @staticmethod
    async def process_delivery(
        session: AsyncSession,
        delivery_id: UUID,
        *,
        now_utc: datetime,
        settings: Settings | None = None,
        webhook_transport: Any = None,
        resolver: ResolverFn | None = None,
        email_sender: EmailSender | None = None,
        is_test: bool = False,
    ) -> int | None:
        """Execute one delivery attempt; returns retry delay seconds if retried, else None."""
        cfg = settings or get_settings()
        bundle = await AlertRepository.get_delivery_bundle(session, delivery_id)
        if bundle is None:
            return None
        delivery, notif, ch = bundle

        if delivery.status in ("sent", "failed", "suppressed"):
            return None

        if ch is None or not ch.enabled:
            delivery.status = "failed"
            delivery.last_error = "channel_disabled_or_deleted"
            delivery.next_attempt_at = None
            delivery.updated_at = now_utc
            await session.commit()
            return None

        delivery.attempts += 1
        delivery.updated_at = now_utc

        if ch.kind == "webhook" and ch.url:
            rule_type = "TEST" if is_test else "ALERT"
            rule_id_str: str | None = None
            if notif.event_id is not None and not is_test:
                ev_res = await session.execute(
                    select(AlertEvent, AlertRule)
                    .join(AlertRule, AlertEvent.rule_id == AlertRule.id)
                    .where(AlertEvent.id == notif.event_id)
                )
                pair = ev_res.first()
                if pair is not None:
                    rule_type = pair[1].rule_type
                    rule_id_str = str(pair[1].id)

            payload_obj = {
                "event": "alert.test" if is_test else "alert.triggered",
                "alert_type": rule_type,
                "severity": notif.severity,
                "title": notif.title,
                "message": notif.body,
                "rule_id": rule_id_str,
                "event_id": str(notif.event_id) if notif.event_id else None,
                "created_at": notif.created_at.isoformat(),
            }
            payload_bytes = json.dumps(payload_obj, separators=(",", ":")).encode()

            outcome = await post_signed_webhook(
                url=ch.url,
                payload_bytes=payload_bytes,
                signing_key=cfg.WEBHOOK_SIGNING_KEY,
                channel_id=ch.id,
                secret_version=ch.secret_version,
                timestamp_unix=int(now_utc.timestamp()),
                environment=cfg.ENVIRONMENT,
                resolver=resolver,
                transport=webhook_transport,
            )
            delivery.last_status_code = outcome.status_code
            if outcome.delivered:
                delivery.status = "sent"
                delivery.last_error = None
                delivery.next_attempt_at = None
                await session.commit()
                return None

            delivery.last_error = outcome.error_reason
            if outcome.permanent_failure:
                delivery.status = "failed"
                delivery.next_attempt_at = None
                await session.commit()
                return None

            delay = get_retry_delay_seconds(delivery.attempts)
            if delay is not None:
                delivery.status = "pending"
                delivery.next_attempt_at = now_utc + timedelta(seconds=delay)
                await session.commit()
                return delay

            delivery.status = "failed"
            delivery.next_attempt_at = None
            await session.commit()
            return None

        if ch.kind == "email":
            sender = email_sender or build_email_sender(cfg)
            user_email = await AlertRepository.get_user_email(session, notif.user_id)
            if sender is None or not user_email or not cfg.EMAIL_FROM:
                delivery.status = "failed"
                delivery.last_error = "email_not_configured"
                delivery.next_attempt_at = None
                await session.commit()
                return None

            try:
                await sender.send(
                    EmailPayload(
                        to_email=user_email,
                        from_email=cfg.EMAIL_FROM,
                        subject=notif.title,
                        body_text=notif.body,
                    )
                )
                delivery.status = "sent"
                delivery.last_error = None
                delivery.next_attempt_at = None
                await session.commit()
                return None
            except Exception as exc:
                err_tag = f"smtp_error:{type(exc).__name__}"
                logger.warning("email_delivery_failed", delivery_id=str(delivery.id), error=err_tag)
                delivery.last_error = err_tag
                delay = get_retry_delay_seconds(delivery.attempts)
                if delay is not None and delivery.attempts < ALERT_DELIVERY_MAX_ATTEMPTS:
                    delivery.status = "pending"
                    delivery.next_attempt_at = now_utc + timedelta(seconds=delay)
                    await session.commit()
                    return delay
                delivery.status = "failed"
                delivery.next_attempt_at = None
                await session.commit()
                return None

        delivery.status = "failed"
        delivery.last_error = "invalid_channel_kind"
        delivery.next_attempt_at = None
        await session.commit()
        return None

    @staticmethod
    async def test_channel(
        session: AsyncSession,
        *,
        user_id: UUID,
        channel_id: UUID,
        now_utc: datetime,
        settings: Settings,
        webhook_transport: Any = None,
        resolver: ResolverFn | None = None,
        email_sender: EmailSender | None = None,
    ) -> TestChannelResponse:
        ch = await AlertRepository.get_channel(session, channel_id, user_id)
        if ch is None:
            raise ChannelNotFoundError()
        if ch.kind == "email" and not settings.email_configured:
            raise EmailNotConfiguredError()

        notif = await AlertRepository.create_notification(
            session,
            user_id=user_id,
            event_id=None,
            title="FolioPilot Test Alert",
            body="This is a test notification from your FolioPilot alert channel settings.",
            severity="info",
            created_at=now_utc,
        )
        delivery = await AlertRepository.create_delivery(
            session,
            notification_id=notif.id,
            channel_id=ch.id,
            status="pending",
            attempts=0,
        )
        await AlertRepository.prune_notifications(
            session, user_id, keep_max=MAX_NOTIFICATIONS_PER_USER
        )
        await session.commit()

        await AlertService.process_delivery(
            session,
            delivery.id,
            now_utc=now_utc,
            settings=settings,
            webhook_transport=webhook_transport,
            resolver=resolver,
            email_sender=email_sender,
            is_test=True,
        )
        await session.refresh(delivery)
        return TestChannelResponse(
            channel_id=str(ch.id),
            delivery_id=str(delivery.id),
            status=delivery.status,  # type: ignore[arg-type]
            last_status_code=delivery.last_status_code,
            last_error=delivery.last_error,
        )
