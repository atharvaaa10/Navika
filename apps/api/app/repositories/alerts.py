"""Thin async repository for Phase 11 alert rules, events, notifications, channels, and deliveries."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.core.constants import MAX_NOTIFICATIONS_PER_USER
from app.models.alert import (
    AlertChannel,
    AlertEvent,
    AlertRule,
    Notification,
    NotificationDelivery,
)
from app.models.sip import Sip
from app.models.user import User


class AlertRepository:
    """User-scoped persistence methods for alerts, notifications, and delivery channels."""

    # --- Rules ---

    @staticmethod
    async def list_rules_by_user(session: AsyncSession, user_id: UUID) -> list[AlertRule]:
        stmt = (
            select(AlertRule)
            .where(AlertRule.user_id == user_id)
            .options(joinedload(AlertRule.portfolio), joinedload(AlertRule.goal))
            .order_by(AlertRule.created_at.desc())
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def list_enabled_rules_by_user(session: AsyncSession, user_id: UUID) -> list[AlertRule]:
        stmt = (
            select(AlertRule)
            .where(AlertRule.user_id == user_id, AlertRule.enabled.is_(True))
            .options(joinedload(AlertRule.portfolio), joinedload(AlertRule.goal))
            .order_by(AlertRule.created_at.asc())
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def count_rules_by_user(session: AsyncSession, user_id: UUID) -> int:
        stmt = select(func.count(AlertRule.id)).where(AlertRule.user_id == user_id)
        res = await session.execute(stmt)
        return int(res.scalar_one() or 0)

    @staticmethod
    async def get_rule(session: AsyncSession, rule_id: UUID, user_id: UUID) -> AlertRule | None:
        stmt = (
            select(AlertRule)
            .where(AlertRule.id == rule_id, AlertRule.user_id == user_id)
            .options(joinedload(AlertRule.portfolio), joinedload(AlertRule.goal))
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def create_rule(
        session: AsyncSession,
        *,
        user_id: UUID,
        rule_type: str,
        portfolio_id: UUID | None,
        goal_id: UUID | None,
        threshold_pct: Decimal | None,
        enabled: bool,
    ) -> AlertRule:
        rule = AlertRule(
            user_id=user_id,
            rule_type=rule_type,
            portfolio_id=portfolio_id,
            goal_id=goal_id,
            threshold_pct=threshold_pct,
            enabled=enabled,
        )
        session.add(rule)
        await session.flush()
        return rule

    @staticmethod
    async def delete_rule(session: AsyncSession, rule_id: UUID, user_id: UUID) -> bool:
        stmt = delete(AlertRule).where(AlertRule.id == rule_id, AlertRule.user_id == user_id)
        res = await session.execute(stmt)
        return int(getattr(res, "rowcount", 0) or 0) > 0

    @staticmethod
    async def touch_rules_evaluated(
        session: AsyncSession, rule_ids: list[UUID], now_utc: datetime
    ) -> None:
        if not rule_ids:
            return
        stmt = (
            update(AlertRule)
            .where(AlertRule.id.in_(rule_ids))
            .values(last_evaluated_at=now_utc, updated_at=now_utc)
        )
        await session.execute(stmt)

    # --- Open Events (Concurrency-Safe) ---

    @staticmethod
    async def get_open_events_by_rule_ids(
        session: AsyncSession, rule_ids: list[UUID]
    ) -> dict[UUID, AlertEvent]:
        if not rule_ids:
            return {}
        stmt = select(AlertEvent).where(
            AlertEvent.rule_id.in_(rule_ids), AlertEvent.resolved_at.is_(None)
        )
        res = await session.execute(stmt)
        return {ev.rule_id: ev for ev in res.scalars().all()}

    @staticmethod
    async def try_open_event(
        session: AsyncSession,
        *,
        rule_id: UUID,
        now_utc: datetime,
        last_value: str | None,
    ) -> AlertEvent | None:
        """Atomically insert an open event; returns None if concurrent tx already opened one."""
        from uuid import uuid4

        new_id = uuid4()
        stmt = (
            pg_insert(AlertEvent)
            .values(
                id=new_id,
                rule_id=rule_id,
                opened_at=now_utc,
                last_notified_at=now_utc,
                resolved_at=None,
                last_value=last_value,
            )
            .on_conflict_do_nothing(
                index_elements=["rule_id"],
                index_where=AlertEvent.resolved_at.is_(None),
            )
            .returning(AlertEvent.id)
        )
        res = await session.execute(stmt)
        inserted_id = res.scalar_one_or_none()
        if inserted_id is None:
            return None
        ev_res = await session.execute(select(AlertEvent).where(AlertEvent.id == inserted_id))
        return ev_res.scalar_one_or_none()

    @staticmethod
    async def update_open_event_renotify(
        session: AsyncSession,
        *,
        event_id: UUID,
        previous_notified_at: datetime,
        now_utc: datetime,
        last_value: str | None,
    ) -> bool:
        """Optimistic CAS update so simultaneous evaluations notify at most once on cooldown."""
        stmt = (
            update(AlertEvent)
            .where(
                AlertEvent.id == event_id,
                AlertEvent.resolved_at.is_(None),
                AlertEvent.last_notified_at == previous_notified_at,
            )
            .values(last_notified_at=now_utc, last_value=last_value)
        )
        res = await session.execute(stmt)
        return int(getattr(res, "rowcount", 0) or 0) > 0

    @staticmethod
    async def resolve_open_event(
        session: AsyncSession,
        *,
        event_id: UUID,
        resolved_at: datetime,
        last_value: str | None,
    ) -> None:
        stmt = (
            update(AlertEvent)
            .where(AlertEvent.id == event_id, AlertEvent.resolved_at.is_(None))
            .values(resolved_at=resolved_at, last_value=last_value)
        )
        await session.execute(stmt)

    @staticmethod
    async def update_open_event_last_value(
        session: AsyncSession, *, event_id: UUID, last_value: str | None
    ) -> None:
        stmt = update(AlertEvent).where(AlertEvent.id == event_id).values(last_value=last_value)
        await session.execute(stmt)

    # --- Batch Input Loaders ---

    @staticmethod
    async def list_user_ids_with_enabled_rules_batch(
        session: AsyncSession, *, offset: int, limit: int
    ) -> list[UUID]:
        stmt = (
            select(AlertRule.user_id)
            .where(AlertRule.enabled.is_(True))
            .distinct()
            .order_by(AlertRule.user_id.asc())
            .offset(offset)
            .limit(limit)
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def list_sips_for_portfolios(
        session: AsyncSession, portfolio_ids: list[UUID]
    ) -> dict[UUID, list[Sip]]:
        if not portfolio_ids:
            return {}
        stmt = (
            select(Sip)
            .where(Sip.portfolio_id.in_(portfolio_ids))
            .options(joinedload(Sip.fund), selectinload(Sip.pauses))
            .order_by(Sip.created_at.asc())
        )
        res = await session.execute(stmt)
        grouped: dict[UUID, list[Sip]] = {pid: [] for pid in portfolio_ids}
        for sip in res.scalars().all():
            grouped.setdefault(sip.portfolio_id, []).append(sip)
        return grouped

    @staticmethod
    async def get_user_email(session: AsyncSession, user_id: UUID) -> str | None:
        res = await session.execute(select(User.email).where(User.id == user_id))
        return res.scalar_one_or_none()

    # --- Notifications & Pruning ---

    @staticmethod
    async def create_notification(
        session: AsyncSession,
        *,
        user_id: UUID,
        event_id: UUID | None,
        title: str,
        body: str,
        severity: str,
        created_at: datetime,
    ) -> Notification:
        notif = Notification(
            user_id=user_id,
            event_id=event_id,
            title=title[:120],
            body=body[:500],
            severity=severity,
            read_at=None,
            created_at=created_at,
        )
        session.add(notif)
        await session.flush()
        return notif

    @staticmethod
    async def prune_notifications(
        session: AsyncSession, user_id: UUID, keep_max: int = MAX_NOTIFICATIONS_PER_USER
    ) -> int:
        keep_ids_sub = (
            select(Notification.id)
            .where(Notification.user_id == user_id)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(keep_max)
        )
        del_stmt = delete(Notification).where(
            Notification.user_id == user_id, Notification.id.not_in(keep_ids_sub)
        )
        res = await session.execute(del_stmt)
        return int(getattr(res, "rowcount", 0) or 0)

    @staticmethod
    async def list_notifications(
        session: AsyncSession,
        *,
        user_id: UUID,
        limit: int,
        offset: int = 0,
        unread_only: bool = False,
    ) -> tuple[list[Notification], bool]:
        stmt = select(Notification).where(Notification.user_id == user_id)
        if unread_only:
            stmt = stmt.where(Notification.read_at.is_(None))
        stmt = (
            stmt.order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset(offset)
            .limit(limit + 1)
        )
        res = await session.execute(stmt)
        rows = list(res.scalars().all())
        has_more = len(rows) > limit
        return rows[:limit], has_more

    @staticmethod
    async def count_unread_notifications(session: AsyncSession, user_id: UUID) -> int:
        stmt = select(func.count(Notification.id)).where(
            Notification.user_id == user_id, Notification.read_at.is_(None)
        )
        res = await session.execute(stmt)
        return int(res.scalar_one() or 0)

    @staticmethod
    async def mark_notification_read(
        session: AsyncSession, *, notification_id: UUID, user_id: UUID, read_at: datetime
    ) -> Notification | None:
        stmt = select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user_id
        )
        res = await session.execute(stmt)
        notif = res.scalar_one_or_none()
        if notif is None:
            return None
        if notif.read_at is None:
            notif.read_at = read_at
            await session.flush()
        return notif

    @staticmethod
    async def mark_all_notifications_read(
        session: AsyncSession, *, user_id: UUID, read_at: datetime
    ) -> int:
        stmt = (
            update(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
            .values(read_at=read_at)
        )
        res = await session.execute(stmt)
        return int(getattr(res, "rowcount", 0) or 0)

    @staticmethod
    async def delete_notification(
        session: AsyncSession, *, notification_id: UUID, user_id: UUID
    ) -> bool:
        stmt = delete(Notification).where(
            Notification.id == notification_id, Notification.user_id == user_id
        )
        res = await session.execute(stmt)
        return int(getattr(res, "rowcount", 0) or 0) > 0

    # --- Channels & Deliveries ---

    @staticmethod
    async def list_channels_by_user(session: AsyncSession, user_id: UUID) -> list[AlertChannel]:
        stmt = (
            select(AlertChannel)
            .where(AlertChannel.user_id == user_id)
            .order_by(AlertChannel.created_at.asc())
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def get_channel(
        session: AsyncSession, channel_id: UUID, user_id: UUID
    ) -> AlertChannel | None:
        stmt = select(AlertChannel).where(
            AlertChannel.id == channel_id, AlertChannel.user_id == user_id
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_email_channel(session: AsyncSession, user_id: UUID) -> AlertChannel | None:
        stmt = select(AlertChannel).where(
            AlertChannel.user_id == user_id, AlertChannel.kind == "email"
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def count_webhooks_by_user(session: AsyncSession, user_id: UUID) -> int:
        stmt = select(func.count(AlertChannel.id)).where(
            AlertChannel.user_id == user_id, AlertChannel.kind == "webhook"
        )
        res = await session.execute(stmt)
        return int(res.scalar_one() or 0)

    @staticmethod
    async def create_channel(
        session: AsyncSession,
        *,
        user_id: UUID,
        kind: str,
        url: str | None,
        enabled: bool = True,
    ) -> AlertChannel:
        ch = AlertChannel(
            user_id=user_id,
            kind=kind,
            url=url,
            secret_version=1,
            enabled=enabled,
        )
        session.add(ch)
        await session.flush()
        return ch

    @staticmethod
    async def delete_channel(session: AsyncSession, channel_id: UUID, user_id: UUID) -> bool:
        stmt = delete(AlertChannel).where(
            AlertChannel.id == channel_id, AlertChannel.user_id == user_id
        )
        res = await session.execute(stmt)
        return int(getattr(res, "rowcount", 0) or 0) > 0

    @staticmethod
    async def count_email_deliveries_since(
        session: AsyncSession, *, user_id: UUID, since_utc: datetime
    ) -> int:
        stmt = (
            select(func.count(NotificationDelivery.id))
            .join(Notification, NotificationDelivery.notification_id == Notification.id)
            .join(AlertChannel, NotificationDelivery.channel_id == AlertChannel.id)
            .where(
                Notification.user_id == user_id,
                AlertChannel.kind == "email",
                NotificationDelivery.status.in_(("pending", "sent")),
                NotificationDelivery.created_at >= since_utc,
            )
        )
        res = await session.execute(stmt)
        return int(res.scalar_one() or 0)

    @staticmethod
    async def create_delivery(
        session: AsyncSession,
        *,
        notification_id: UUID,
        channel_id: UUID | None,
        status: str,
        attempts: int = 0,
        last_error: str | None = None,
    ) -> NotificationDelivery:
        delivery = NotificationDelivery(
            notification_id=notification_id,
            channel_id=channel_id,
            status=status,
            attempts=attempts,
            last_error=last_error,
        )
        session.add(delivery)
        await session.flush()
        return delivery

    @staticmethod
    async def get_delivery_bundle(
        session: AsyncSession, delivery_id: UUID
    ) -> tuple[NotificationDelivery, Notification, AlertChannel | None] | None:
        stmt = select(NotificationDelivery).where(NotificationDelivery.id == delivery_id)
        d_res = await session.execute(stmt)
        delivery = d_res.scalar_one_or_none()
        if delivery is None:
            return None

        n_res = await session.execute(
            select(Notification).where(Notification.id == delivery.notification_id)
        )
        notif = n_res.scalar_one_or_none()
        if notif is None:
            return None

        ch: AlertChannel | None = None
        if delivery.channel_id is not None:
            c_res = await session.execute(
                select(AlertChannel).where(AlertChannel.id == delivery.channel_id)
            )
            ch = c_res.scalar_one_or_none()
        return delivery, notif, ch

    @staticmethod
    async def list_latest_deliveries_by_channel_ids(
        session: AsyncSession, channel_ids: list[UUID]
    ) -> dict[UUID, list[NotificationDelivery]]:
        if not channel_ids:
            return {}
        stmt = (
            select(NotificationDelivery)
            .where(NotificationDelivery.channel_id.in_(channel_ids))
            .order_by(NotificationDelivery.created_at.desc())
            .limit(50)
        )
        res = await session.execute(stmt)
        grouped: dict[UUID, list[NotificationDelivery]] = {cid: [] for cid in channel_ids}
        for row in res.scalars().all():
            if row.channel_id is not None and len(grouped[row.channel_id]) < 5:
                grouped[row.channel_id].append(row)
        return grouped

    @staticmethod
    async def get_last_evaluation_time(session: AsyncSession, user_id: UUID) -> datetime | None:
        stmt = select(func.max(AlertRule.last_evaluated_at)).where(AlertRule.user_id == user_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()
