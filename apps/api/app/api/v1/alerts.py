"""REST API router for Phase 11 Alerts, Notifications, Delivery Channels, and Evaluation."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

import redis.asyncio as redis_async
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_clock, get_current_user, get_db_session, get_redis_client
from app.core.config import Settings, get_settings
from app.core.constants import (
    ALERT_API_REQUESTS_PER_MIN,
    ALERT_CHANNEL_TEST_PER_HOUR,
    ALERT_EVALUATE_MANUAL_PER_HOUR,
)
from app.core.errors import RateLimitedError
from app.models.user import User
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
from app.schemas.envelope import SuccessEnvelope
from app.services.alert_service import AlertService
from app.services.email_sender import EmailSender
from app.services.rate_limit import check_rate_limit
from app.services.webhook import ResolverFn

router = APIRouter(prefix="/alerts", tags=["alerts"])


def get_alert_email_sender() -> EmailSender | None:
    """Overridable dependency supplying an EmailSender for tests or custom injection."""
    return None


def get_alert_webhook_transport() -> Any:
    """Overridable dependency supplying an httpx.AsyncBaseTransport for tests."""
    return None


def get_alert_dns_resolver() -> ResolverFn | None:
    """Overridable dependency supplying a DNS resolver for SSRF tests."""
    return None


async def _enforce_alert_rate_limit(
    redis_client: redis_async.Redis,
    user_id: UUID,
    clock: datetime,
    *,
    prefix: str = "rl_alerts_api",
    limit: int = ALERT_API_REQUESTS_PER_MIN,
    window_seconds: int = 60,
) -> None:
    res = await check_rate_limit(
        redis_client,
        prefix=prefix,
        identifier=str(user_id),
        limit=limit,
        window_seconds=window_seconds,
        now_timestamp=int(clock.timestamp()),
    )
    if not res.allowed:
        raise RateLimitedError(
            "Alert rate limit exceeded. Please slow down.",
            retry_after=res.retry_after,
        )


# --- Rules ---


@router.get("/rules", response_model=SuccessEnvelope[AlertRulesListResponse])
async def list_alert_rules(
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[AlertRulesListResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.list_rules(session, current_user.id)
    return SuccessEnvelope(data=data)


@router.post(
    "/rules",
    response_model=SuccessEnvelope[AlertRuleItemSchema],
    status_code=status.HTTP_201_CREATED,
)
async def create_alert_rule(
    payload: CreateAlertRuleRequest,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[AlertRuleItemSchema]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.create_rule(session, user_id=current_user.id, payload=payload)
    return SuccessEnvelope(data=data)


@router.patch("/rules/{rule_id}", response_model=SuccessEnvelope[AlertRuleItemSchema])
async def update_alert_rule(
    rule_id: UUID,
    payload: UpdateAlertRuleRequest,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[AlertRuleItemSchema]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.update_rule(
        session,
        user_id=current_user.id,
        rule_id=rule_id,
        payload=payload,
        now_utc=clock,
    )
    return SuccessEnvelope(data=data)


@router.delete("/rules/{rule_id}", response_model=SuccessEnvelope[DeleteAlertRuleResponse])
async def delete_alert_rule(
    rule_id: UUID,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[DeleteAlertRuleResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.delete_rule(session, user_id=current_user.id, rule_id=rule_id)
    return SuccessEnvelope(data=data)


# --- Notifications ---


@router.get("/notifications", response_model=SuccessEnvelope[NotificationsListResponse])
async def list_notifications(
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    unread_only: bool = Query(default=False),
) -> SuccessEnvelope[NotificationsListResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.list_notifications(
        session,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
        unread_only=unread_only,
    )
    return SuccessEnvelope(data=data)


@router.get("/notifications/unread-count", response_model=SuccessEnvelope[UnreadCountResponse])
async def get_unread_count(
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[UnreadCountResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.unread_count(session, user_id=current_user.id)
    return SuccessEnvelope(data=data)


@router.post(
    "/notifications/{notification_id}/read", response_model=SuccessEnvelope[NotificationItemSchema]
)
async def mark_notification_read(
    notification_id: UUID,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[NotificationItemSchema]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.mark_read(
        session,
        user_id=current_user.id,
        notification_id=notification_id,
        now_utc=clock,
    )
    return SuccessEnvelope(data=data)


@router.post("/notifications/read-all", response_model=SuccessEnvelope[MarkAllReadResponse])
async def mark_all_notifications_read(
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[MarkAllReadResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.mark_all_read(session, user_id=current_user.id, now_utc=clock)
    return SuccessEnvelope(data=data)


@router.delete(
    "/notifications/{notification_id}",
    response_model=SuccessEnvelope[DeleteNotificationResponse],
)
async def delete_notification(
    notification_id: UUID,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[DeleteNotificationResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.delete_notification(
        session, user_id=current_user.id, notification_id=notification_id
    )
    return SuccessEnvelope(data=data)


# --- Channels ---


@router.get("/channels", response_model=SuccessEnvelope[AlertChannelsListResponse])
async def list_alert_channels(
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SuccessEnvelope[AlertChannelsListResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.list_channels(
        session, user_id=current_user.id, account_email=current_user.email, settings=settings
    )
    return SuccessEnvelope(data=data)


@router.post(
    "/channels",
    response_model=SuccessEnvelope[CreateAlertChannelResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_alert_channel(
    payload: CreateAlertChannelRequest,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_settings)],
    resolver: Annotated[ResolverFn | None, Depends(get_alert_dns_resolver)],
) -> SuccessEnvelope[CreateAlertChannelResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.create_channel(
        session,
        user_id=current_user.id,
        payload=payload,
        settings=settings,
        resolver=resolver,
    )
    return SuccessEnvelope(data=data)


@router.patch("/channels/{channel_id}", response_model=SuccessEnvelope[AlertChannelItemSchema])
async def update_alert_channel(
    channel_id: UUID,
    payload: UpdateAlertChannelRequest,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SuccessEnvelope[AlertChannelItemSchema]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.update_channel(
        session,
        user_id=current_user.id,
        channel_id=channel_id,
        payload=payload,
        settings=settings,
        now_utc=clock,
    )
    return SuccessEnvelope(data=data)


@router.delete("/channels/{channel_id}", response_model=SuccessEnvelope[DeleteAlertChannelResponse])
async def delete_alert_channel(
    channel_id: UUID,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[DeleteAlertChannelResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.delete_channel(
        session, user_id=current_user.id, channel_id=channel_id
    )
    return SuccessEnvelope(data=data)


@router.post(
    "/channels/{channel_id}/rotate-secret", response_model=SuccessEnvelope[RotateSecretResponse]
)
async def rotate_channel_secret(
    channel_id: UUID,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SuccessEnvelope[RotateSecretResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.rotate_webhook_secret(
        session,
        user_id=current_user.id,
        channel_id=channel_id,
        settings=settings,
        now_utc=clock,
    )
    return SuccessEnvelope(data=data)


@router.post("/channels/{channel_id}/test", response_model=SuccessEnvelope[TestChannelResponse])
async def test_alert_channel(
    channel_id: UUID,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_settings)],
    email_sender: Annotated[EmailSender | None, Depends(get_alert_email_sender)],
    webhook_transport: Annotated[Any, Depends(get_alert_webhook_transport)],
    resolver: Annotated[ResolverFn | None, Depends(get_alert_dns_resolver)],
) -> SuccessEnvelope[TestChannelResponse]:
    await _enforce_alert_rate_limit(
        redis_client,
        current_user.id,
        clock,
        prefix="rl_alert_channel_test",
        limit=ALERT_CHANNEL_TEST_PER_HOUR,
        window_seconds=3600,
    )
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.test_channel(
        session,
        user_id=current_user.id,
        channel_id=channel_id,
        now_utc=clock,
        settings=settings,
        webhook_transport=webhook_transport,
        resolver=resolver,
        email_sender=email_sender,
    )
    return SuccessEnvelope(data=data)


# --- Status & Manual Evaluation ---


@router.get("/status", response_model=SuccessEnvelope[AlertsStatusResponse])
async def get_alerts_status(
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SuccessEnvelope[AlertsStatusResponse]:
    await _enforce_alert_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    data = await AlertService.get_status(session, user_id=current_user.id, settings=settings)
    return SuccessEnvelope(data=data)


@router.post("/evaluate", response_model=SuccessEnvelope[EvaluateAlertsResponse])
async def evaluate_alerts_manual(
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SuccessEnvelope[EvaluateAlertsResponse]:
    await _enforce_alert_rate_limit(
        redis_client,
        current_user.id,
        clock,
        prefix="rl_alert_eval_manual",
        limit=ALERT_EVALUATE_MANUAL_PER_HOUR,
        window_seconds=3600,
    )
    response.headers["Cache-Control"] = "no-store"
    summary, _delivery_ids = await AlertService.evaluate_user_alerts(
        session,
        user_id=current_user.id,
        now_utc=clock,
        settings=settings,
        enqueue_delivery=True,
    )
    return SuccessEnvelope(data=summary)
