"""Pydantic request and response schemas for Phase 11 Alerts, Notifications, and Channels."""

from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

RuleTypeLiteral = Literal["DRIFT_ABOVE", "SIP_DELAYED", "GOAL_OFF_TRACK"]
SeverityLiteral = Literal["info", "warning"]
ChannelKindLiteral = Literal["webhook", "email"]
DeliveryStatusLiteral = Literal["pending", "sent", "failed", "suppressed"]


# --- Rules ---


class CreateAlertRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_type: RuleTypeLiteral
    portfolio_id: UUID | None = None
    goal_id: UUID | None = None
    threshold_pct: Decimal | None = Field(default=None)
    enabled: bool = True


class UpdateAlertRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    threshold_pct: Decimal | None = None


class AlertRuleItemSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    rule_type: RuleTypeLiteral
    portfolio_id: str | None
    portfolio_name: str | None
    goal_id: str | None
    goal_name: str | None
    threshold_pct: str | None
    enabled: bool
    has_open_event: bool
    last_evaluated_at: str | None
    last_value: str | None
    created_at: str
    updated_at: str


class AlertRulesListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AlertRuleItemSchema]
    max_rules: int


class DeleteAlertRuleResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    deleted: bool


# --- Notifications ---


class NotificationItemSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    event_id: str | None
    title: str
    body: str
    severity: SeverityLiteral
    read_at: str | None
    created_at: str


class NotificationsListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[NotificationItemSchema]
    has_more: bool


class UnreadCountResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unread_count: int


class MarkAllReadResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    marked_count: int


class DeleteNotificationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    deleted: bool


# --- Channels & Deliveries ---


class CreateAlertChannelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ChannelKindLiteral
    url: str | None = None
    enabled: bool = True


class UpdateAlertChannelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class DeliverySummarySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    status: DeliveryStatusLiteral
    attempts: int
    last_status_code: int | None
    last_error: str | None
    created_at: str


class AlertChannelItemSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: ChannelKindLiteral
    url_host: str | None
    url: str | None
    secret_version: int
    enabled: bool
    created_at: str
    updated_at: str
    recent_deliveries: list[DeliverySummarySchema] = Field(default_factory=list)


class CreateAlertChannelResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: AlertChannelItemSchema
    signing_secret: str | None = None


class RotateSecretResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_id: str
    secret_version: int
    signing_secret: str


class AlertChannelsListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AlertChannelItemSchema]
    email_configured: bool
    account_email: str
    max_webhooks: int


class DeleteAlertChannelResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    deleted: bool


class TestChannelResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_id: str
    delivery_id: str
    status: DeliveryStatusLiteral
    last_status_code: int | None
    last_error: str | None


class AlertsStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email_configured: bool
    email_enabled: bool
    webhooks_count: int
    max_webhooks: int
    rules_count: int
    max_rules: int
    unread_count: int
    last_evaluated_at: str | None


class EvaluateAlertsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluated_rules: int
    opened_events: int
    renotified_events: int
    resolved_events: int
    notifications_created: int
    deliveries_enqueued: int
    skipped_rules: int
