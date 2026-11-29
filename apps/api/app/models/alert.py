"""SQLAlchemy ORM models for Phase 11 Alerts, Notifications, Channels, and Deliveries."""

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.goal import Goal
    from app.models.portfolio import Portfolio


class AlertRule(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """User-configured alert rule evaluated on schedule or manually."""

    __tablename__ = "alert_rules"
    __table_args__ = (
        CheckConstraint(
            "rule_type IN ('DRIFT_ABOVE', 'SIP_DELAYED', 'GOAL_OFF_TRACK')",
            name="ck_alert_rules_rule_type",
        ),
        CheckConstraint(
            "(rule_type IN ('DRIFT_ABOVE', 'SIP_DELAYED') AND portfolio_id IS NOT NULL AND goal_id IS NULL) "
            "OR (rule_type = 'GOAL_OFF_TRACK' AND goal_id IS NOT NULL AND portfolio_id IS NULL)",
            name="ck_alert_rules_target_column",
        ),
        CheckConstraint(
            "(rule_type = 'DRIFT_ABOVE' AND threshold_pct IS NOT NULL AND threshold_pct >= 1 AND threshold_pct <= 50) "
            "OR (rule_type != 'DRIFT_ABOVE' AND threshold_pct IS NULL)",
            name="ck_alert_rules_threshold",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False)
    portfolio_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("portfolios.id", ondelete="CASCADE"),
        nullable=True,
    )
    goal_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("goals.id", ondelete="CASCADE"),
        nullable=True,
    )
    threshold_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    last_evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    portfolio: Mapped["Portfolio | None"] = relationship("Portfolio")
    goal: Mapped["Goal | None"] = relationship("Goal")


class AlertEvent(Base, UUIDPrimaryKeyMixin):
    """Stateful alert incident lifecycle per rule (at most one open event)."""

    __tablename__ = "alert_events"
    __table_args__ = (
        Index(
            "uq_alert_events_one_open_per_rule",
            "rule_id",
            unique=True,
            postgresql_where=text("resolved_at IS NULL"),
        ),
    )

    rule_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("alert_rules.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_notified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_value: Mapped[str | None] = mapped_column(Text, nullable=True)


class Notification(Base, UUIDPrimaryKeyMixin):
    """In-app notification shown in header bell and /alerts."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("severity IN ('info', 'warning')", name="ck_notifications_severity"),
        CheckConstraint("char_length(title) <= 120", name="ck_notifications_title_len"),
        CheckConstraint("char_length(body) <= 500", name="ck_notifications_body_len"),
        Index(
            "ix_notifications_user_read_created",
            "user_id",
            "read_at",
            text("created_at DESC"),
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("alert_events.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    body: Mapped[str] = mapped_column(String(500), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AlertChannel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """User-configured outbound alert delivery channel (webhook or account email)."""

    __tablename__ = "alert_channels"
    __table_args__ = (
        CheckConstraint("kind IN ('webhook', 'email')", name="ck_alert_channels_kind"),
        CheckConstraint(
            "(kind = 'webhook' AND url IS NOT NULL) OR (kind = 'email' AND url IS NULL)",
            name="ck_alert_channels_url_by_kind",
        ),
        Index(
            "uq_alert_channels_one_email_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("kind = 'email'"),
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret_version: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text("1"), nullable=False
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )


class NotificationDelivery(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Per-channel delivery attempt and status tracking for an alert notification."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'suppressed')",
            name="ck_notification_deliveries_status",
        ),
    )

    notification_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("notifications.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    channel_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("alert_channels.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    attempts: Mapped[int] = mapped_column(
        SmallInteger, default=0, server_default=text("0"), nullable=False
    )
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status_code: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
