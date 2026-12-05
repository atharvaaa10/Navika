"""Integration tests for Phase 11 Alerts API routes, evaluation, delivery, limits, and security."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
import redis.asyncio as redis_async
from httpx import AsyncClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_clock
from app.api.v1.alerts import (
    get_alert_dns_resolver,
    get_alert_email_sender,
    get_alert_webhook_transport,
)
from app.core.config import Settings, get_settings
from app.core.constants import (
    ALERT_CHANNEL_TEST_PER_HOUR,
    ALERT_EVALUATE_MANUAL_PER_HOUR,
    MAX_ALERT_RULES_PER_USER,
    MAX_NOTIFICATIONS_PER_USER,
    MAX_WEBHOOKS_PER_USER,
)
from app.core.synthetic_funds import SYNTHETIC_DEBT_FUND, SYNTHETIC_ISIN_FUND_A
from app.models.alert import AlertChannel, AlertEvent, AlertRule, Notification, NotificationDelivery
from app.services.alert_service import AlertService
from app.services.email_sender import FakeEmailSender
from app.services.webhook import sign_webhook_payload
from app.workers.tasks import LOCK_KEY_ALERTS_EVAL, _async_evaluate_alerts
from tests.conftest import get_test_session_factory

PUBLIC_DNS_IP = ["93.184.216.34"]


async def _auth_headers(client: AsyncClient, email: str) -> dict[str, str]:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    token = str(res.json()["data"]["access_token"])
    return {"Authorization": f"Bearer {token}"}


def _set_overrides(
    client: AsyncClient,
    *,
    clock_dt: datetime | None = None,
    settings_override: Settings | None = None,
    email_sender: Any = None,
    webhook_transport: Any = None,
    resolver: Any = None,
) -> None:
    transport = getattr(client, "_transport", None)
    test_app = getattr(transport, "app", None)
    assert test_app is not None
    if clock_dt is not None:
        test_app.dependency_overrides[get_clock] = lambda: clock_dt
    if settings_override is not None:
        test_app.dependency_overrides[get_settings] = lambda: settings_override
    if email_sender is not None:
        test_app.dependency_overrides[get_alert_email_sender] = lambda: email_sender
    if webhook_transport is not None:
        test_app.dependency_overrides[get_alert_webhook_transport] = lambda: webhook_transport
    if resolver is not None:
        test_app.dependency_overrides[get_alert_dns_resolver] = lambda: resolver


def _clear_overrides(client: AsyncClient) -> None:
    transport = getattr(client, "_transport", None)
    test_app = getattr(transport, "app", None)
    if test_app is not None:
        for dep in (
            get_clock,
            get_settings,
            get_alert_email_sender,
            get_alert_webhook_transport,
            get_alert_dns_resolver,
        ):
            test_app.dependency_overrides.pop(dep, None)


def _public_resolver(_host: str, _port: int) -> list[str]:
    return PUBLIC_DNS_IP


def _future_goal_date(days: int = 180) -> str:
    return (datetime.now(UTC).date() + timedelta(days=days)).isoformat()


@pytest.mark.asyncio
async def test_drift_sip_goal_end_to_end_hysteresis_and_cooldown(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: None
) -> None:
    """Verify DRIFT_ABOVE hysteresis/cooldown, SIP_DELAYED skip vs delayed, and GOAL_OFF_TRACK."""
    headers = await _auth_headers(client, "alerts_e2e_logic@example.com")

    # 1. Portfolio for drift: 65200 equity + 34800 debt against 60/40 targets => drift = 5.20%
    r_p = await client.post("/api/v1/portfolios", json={"name": "DriftPort"}, headers=headers)
    assert r_p.status_code == 201
    port_id = str(r_p.json()["data"]["id"])

    r_t = await client.put(
        f"/api/v1/portfolios/{port_id}/targets",
        json={
            "targets": [
                {"asset_class": "equity", "target_pct": "60.00"},
                {"asset_class": "debt", "target_pct": "40.00"},
            ]
        },
        headers=headers,
    )
    assert r_t.status_code == 200

    for scheme_code, units, nav, amt in (
        (SYNTHETIC_ISIN_FUND_A.scheme_code, "652.0000", "100.00", "65200.00"),
        (SYNTHETIC_DEBT_FUND.scheme_code, "1392.0000", "25.00", "34800.00"),
    ):
        r_tx = await client.post(
            f"/api/v1/portfolios/{port_id}/transactions",
            json={
                "scheme_code": scheme_code,
                "txn_type": "buy",
                "units": units,
                "nav": nav,
                "txn_date": "2026-10-01",
                "amount": amt,
            },
            headers=headers,
        )
        assert r_tx.status_code == 201

    # Verify Phase 3A holdings contract still works untouched
    r_h = await client.get(f"/api/v1/portfolios/{port_id}/holdings", headers=headers)
    assert r_h.status_code == 200
    assert len(r_h.json()["data"]["items"]) == 2

    # 2. SIP portfolio: one skipped installment should NEVER trigger; delayed (>7d) SHOULD trigger
    day1 = datetime(2026, 11, 1, 7, 15, tzinfo=UTC)
    _set_overrides(client, clock_dt=day1)
    r_p_sip = await client.post("/api/v1/portfolios", json={"name": "SipPort"}, headers=headers)
    sip_port_id = str(r_p_sip.json()["data"]["id"])
    r_sip = await client.post(
        f"/api/v1/portfolios/{sip_port_id}/sips",
        json={
            "scheme_code": SYNTHETIC_ISIN_FUND_A.scheme_code,
            "amount": "5000.00",
            "day_of_month": 15,
            "start_date": "2026-10-15",
        },
        headers=headers,
    )
    assert r_sip.status_code == 201
    sip_id = UUID(str(r_sip.json()["data"]["id"]))

    # Skip the auto-generated 2026-10-15 installment (>7d old, skipped => NEVER breaches)
    inst_res = await client.get(
        f"/api/v1/portfolios/{sip_port_id}/sips/{sip_id}/installments", headers=headers
    )
    inst_items = inst_res.json()["data"]["items"]
    assert len(inst_items) == 1
    r_skip = await client.post(
        f"/api/v1/portfolios/{sip_port_id}/sips/{sip_id}/installments/{inst_items[0]['id']}/skip",
        headers=headers,
    )
    assert r_skip.status_code == 200

    # 3. Goal that is off_track initially (target 1M in 30 days with 0 savings)
    r_g = await client.post(
        "/api/v1/goals",
        json={
            "name": "Near Goal",
            "target_amount": "1000000.00",
            "target_date": "2026-12-01",
            "manual_current_value": "10000.00",
            "manual_monthly_sip": "1000.00",
            "portfolio_ids": [],
            "sip_ids": [],
        },
        headers=headers,
    )
    assert r_g.status_code == 201
    goal_id = str(r_g.json()["data"]["id"])

    # Create all 3 rules
    for payload in (
        {"rule_type": "DRIFT_ABOVE", "portfolio_id": port_id, "threshold_pct": "5.00"},
        {"rule_type": "SIP_DELAYED", "portfolio_id": sip_port_id},
        {"rule_type": "GOAL_OFF_TRACK", "goal_id": goal_id},
    ):
        rc = await client.post("/api/v1/alerts/rules", json=payload, headers=headers)
        assert rc.status_code == 201

    day1 = datetime(2026, 11, 1, 7, 15, tzinfo=UTC)
    _set_overrides(client, clock_dt=day1)

    try:
        # Day 1 evaluation: DRIFT_ABOVE opens (5.20), GOAL_OFF_TRACK opens, SIP_DELAYED does NOT breach (skipped ignored)
        ev1 = await client.post("/api/v1/alerts/evaluate", headers=headers)
        assert ev1.status_code == 200
        assert ev1.headers.get("Cache-Control") == "no-store"
        d1 = ev1.json()["data"]
        assert d1["evaluated_rules"] == 3
        assert d1["opened_events"] == 2
        assert d1["notifications_created"] == 2

        # Day 2 (hysteresis test): shift target 60.40/39.60 => drift = 4.80 (>= 4.50 stays OPEN, no notif)
        await client.put(
            f"/api/v1/portfolios/{port_id}/targets",
            json={
                "targets": [
                    {"asset_class": "equity", "target_pct": "60.40"},
                    {"asset_class": "debt", "target_pct": "39.60"},
                ]
            },
            headers=headers,
        )
        day2 = day1 + timedelta(days=1)
        _set_overrides(client, clock_dt=day2)
        ev2 = await client.post("/api/v1/alerts/evaluate", headers=headers)
        assert ev2.status_code == 200
        d2 = ev2.json()["data"]
        assert d2["opened_events"] == 0
        assert d2["resolved_events"] == 0
        assert d2["notifications_created"] == 0

        # Day 4 (within same 7d cooldown, drop below hysteresis: target 60.80/39.20 => drift = 4.40 < 4.50 => RESOLVES silently)
        await client.put(
            f"/api/v1/portfolios/{port_id}/targets",
            json={
                "targets": [
                    {"asset_class": "equity", "target_pct": "60.80"},
                    {"asset_class": "debt", "target_pct": "39.20"},
                ]
            },
            headers=headers,
        )
        day4 = day1 + timedelta(days=3)
        _set_overrides(client, clock_dt=day4)
        ev3 = await client.post("/api/v1/alerts/evaluate", headers=headers)
        assert ev3.status_code == 200
        d3 = ev3.json()["data"]
        assert d3["resolved_events"] == 1
        assert d3["notifications_created"] == 0

        # Day 8 (7 days after Day 1): GOAL_OFF_TRACK hits 7-day cooldown -> RE-NOTIFIES!
        # Note: reset eval rate limit only when testing rate limit separately; here 3 calls/hr used on day1..day8?
        # Wait: day1 -> day8 is 7 days apart so sliding hour window expired automatically!
        day8 = day1 + timedelta(days=7)
        _set_overrides(client, clock_dt=day8)

        # Add SIP 2 backdated to 2026-10-28 (>7d pending on 2026-11-08) -> SIP_DELAYED OPENS!
        r_sip2 = await client.post(
            f"/api/v1/portfolios/{sip_port_id}/sips",
            json={
                "scheme_code": SYNTHETIC_ISIN_FUND_A.scheme_code,
                "amount": "5000.00",
                "day_of_month": 28,
                "start_date": "2026-10-28",
            },
            headers=headers,
        )
        assert r_sip2.status_code == 201

        ev4 = await client.post("/api/v1/alerts/evaluate", headers=headers)
        assert ev4.status_code == 200
        d4 = ev4.json()["data"]
        assert d4["opened_events"] == 1  # SIP_DELAYED
        assert d4["renotified_events"] == 1  # GOAL_OFF_TRACK
        assert d4["notifications_created"] == 2

        # Day 9: re-open DRIFT_ABOVE after resolve by setting 60/40 targets again -> new event & notification
        await client.put(
            f"/api/v1/portfolios/{port_id}/targets",
            json={
                "targets": [
                    {"asset_class": "equity", "target_pct": "60.00"},
                    {"asset_class": "debt", "target_pct": "40.00"},
                ]
            },
            headers=headers,
        )
        day9 = day8 + timedelta(days=1)
        _set_overrides(client, clock_dt=day9)
        ev5 = await client.post("/api/v1/alerts/evaluate", headers=headers)
        assert ev5.status_code == 200
        assert ev5.json()["data"]["opened_events"] == 1
        assert ev5.json()["data"]["notifications_created"] == 1

        # Verify notifications list, unread count, mark read, mark all read, delete
        unread_res = await client.get("/api/v1/alerts/notifications/unread-count", headers=headers)
        assert unread_res.status_code == 200
        assert unread_res.headers.get("Cache-Control") == "no-store"
        assert unread_res.json()["data"]["unread_count"] == 5

        list_res = await client.get("/api/v1/alerts/notifications", headers=headers)
        assert list_res.status_code == 200
        items = list_res.json()["data"]["items"]
        assert len(items) == 5

        first_id = items[0]["id"]
        mark_one = await client.post(
            f"/api/v1/alerts/notifications/{first_id}/read", headers=headers
        )
        assert mark_one.status_code == 200
        assert mark_one.json()["data"]["read_at"] is not None

        unread_only = await client.get(
            "/api/v1/alerts/notifications?unread_only=true", headers=headers
        )
        assert len(unread_only.json()["data"]["items"]) == 4

        mark_all = await client.post("/api/v1/alerts/notifications/read-all", headers=headers)
        assert mark_all.status_code == 200
        assert mark_all.json()["data"]["marked_count"] == 4

        del_res = await client.delete(f"/api/v1/alerts/notifications/{first_id}", headers=headers)
        assert del_res.status_code == 200
        assert del_res.json()["data"]["deleted"] is True
    finally:
        _clear_overrides(client)


@pytest.mark.asyncio
async def test_concurrent_evaluation_dedup_and_redis_lock(
    client: AsyncClient, test_session: AsyncSession, test_redis: redis_async.Redis
) -> None:
    """Simultaneous evaluate runs produce exactly one open event & notification; lock skips concurrent beat."""
    headers = await _auth_headers(client, "alerts_concurrency@example.com")
    r_g = await client.post(
        "/api/v1/goals",
        json={
            "name": "Concurrent Goal",
            "target_amount": "5000000.00",
            "target_date": _future_goal_date(),
            "manual_current_value": "1000.00",
            "manual_monthly_sip": "100.00",
            "portfolio_ids": [],
            "sip_ids": [],
        },
        headers=headers,
    )
    assert r_g.status_code == 201
    goal_id = str(r_g.json()["data"]["id"])
    r_rule = await client.post(
        "/api/v1/alerts/rules",
        json={"rule_type": "GOAL_OFF_TRACK", "goal_id": goal_id},
        headers=headers,
    )
    assert r_rule.status_code == 201
    rule_uuid = UUID(str(r_rule.json()["data"]["id"]))

    rule_row = (
        await test_session.execute(select(AlertRule).where(AlertRule.id == rule_uuid))
    ).scalar_one()
    user_uuid = rule_row.user_id

    factory = get_test_session_factory()
    now_dt = datetime(2026, 11, 1, 7, 15, tzinfo=UTC)
    cfg = get_settings()

    async def _run_once() -> int:
        async with factory() as sess:
            summary, _ = await AlertService.evaluate_user_alerts(
                sess, user_id=user_uuid, now_utc=now_dt, settings=cfg, enqueue_delivery=False
            )
            return summary.notifications_created

    results = await asyncio.gather(_run_once(), _run_once())
    assert sum(results) == 1

    events = (
        (await test_session.execute(select(AlertEvent).where(AlertEvent.rule_id == rule_uuid)))
        .scalars()
        .all()
    )
    assert len(events) == 1
    notifs = (
        (await test_session.execute(select(Notification).where(Notification.user_id == user_uuid)))
        .scalars()
        .all()
    )
    assert len(notifs) == 1

    # Beat lock prevents concurrent _async_evaluate_alerts run
    await test_redis.set(LOCK_KEY_ALERTS_EVAL, "other-worker", ex=60)
    try:
        skipped = await _async_evaluate_alerts(
            db_url=cfg.TEST_DATABASE_URL, redis_url=cfg.TEST_REDIS_URL, enqueue_delivery=False
        )
        assert skipped == {"status": "skipped", "reason": "lock_held"}
    finally:
        await test_redis.delete(LOCK_KEY_ALERTS_EVAL)

    # Without lock, _async_evaluate_alerts evaluates cleanly with no extra notification
    completed = await _async_evaluate_alerts(
        db_url=cfg.TEST_DATABASE_URL,
        redis_url=cfg.TEST_REDIS_URL,
        now_utc=now_dt + timedelta(hours=1),
        enqueue_delivery=False,
    )
    assert completed["status"] == "complete"
    assert completed["notifications_total"] == 0


@pytest.mark.asyncio
async def test_webhook_delivery_hmac_retries_ssrf_rebind_and_redirects(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    """Verify webhook 200+HMAC, 5xx retries -> 200, 4xx fail, 3xx unfollowed, and send-time SSRF block."""
    headers = await _auth_headers(client, "alerts_webhook@example.com")
    _set_overrides(client, resolver=_public_resolver)
    try:
        secret_token_in_url = "tok_very_sensitive_webhook_path"
        webhook_url = f"https://hooks.example.com/{secret_token_in_url}"
        rc = await client.post(
            "/api/v1/alerts/channels",
            json={"kind": "webhook", "url": webhook_url, "enabled": True},
            headers=headers,
        )
        assert rc.status_code == 201
        assert rc.headers.get("Cache-Control") == "no-store"
        ch_id = UUID(str(rc.json()["data"]["channel"]["id"]))
        signing_secret = str(rc.json()["data"]["signing_secret"])
        assert signing_secret

        # List channels never returns signing_secret
        listed = await client.get("/api/v1/alerts/channels", headers=headers)
        assert listed.status_code == 200
        ch_item = listed.json()["data"]["items"][0]
        assert ch_item["url_host"] == "hooks.example.com"
        assert "signing_secret" not in ch_item
        assert ch_item["url"] == webhook_url

        # 1. Test channel 200 OK & HMAC verification
        captured_headers: dict[str, str] = {}
        captured_body: bytes = b""

        def ok_handler(request: httpx.Request) -> httpx.Response:
            nonlocal captured_body
            captured_headers.update({k.lower(): v for k, v in request.headers.items()})
            captured_body = request.content
            return httpx.Response(200, json={"ok": True})

        _set_overrides(
            client,
            resolver=_public_resolver,
            webhook_transport=httpx.MockTransport(ok_handler),
        )
        rt = await client.post(f"/api/v1/alerts/channels/{ch_id}/test", headers=headers)
        assert rt.status_code == 200
        assert rt.json()["data"]["status"] == "sent"
        assert rt.json()["data"]["last_status_code"] == 200

        sig = captured_headers["x-foliopilot-signature"]
        ts_part = next(p for p in sig.split(",") if p.startswith("t="))
        ts_val = int(ts_part.removeprefix("t="))
        expected_sig = sign_webhook_payload(signing_secret, ts_val, captured_body)
        assert sig == expected_sig
        assert json.loads(captured_body)["title"] == "FolioPilot Test Alert"

        # Seed notification + deliveries directly via DB for retry/4xx/3xx/rebind matrix
        ch_row = (
            await test_session.execute(select(AlertChannel).where(AlertChannel.id == ch_id))
        ).scalar_one()
        notif = Notification(
            user_id=ch_row.user_id,
            title="Delivery Test",
            body="Secret message body must not leak",
            severity="warning",
        )
        test_session.add(notif)
        await test_session.flush()

        async def _new_delivery() -> UUID:
            d = NotificationDelivery(
                notification_id=notif.id,
                channel_id=ch_row.id,
                status="pending",
                attempts=0,
            )
            test_session.add(d)
            await test_session.commit()
            return d.id

        # 2. 5xx retries (60s -> 300s) then 200 -> sent
        calls = 0

        def retry_handler(_req: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(503) if calls < 3 else httpx.Response(200)

        d_retry_id = await _new_delivery()
        t0 = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)
        retry_transport = httpx.MockTransport(retry_handler)

        delay1 = await AlertService.process_delivery(
            test_session,
            d_retry_id,
            now_utc=t0,
            webhook_transport=retry_transport,
            resolver=_public_resolver,
        )
        assert delay1 == 60
        delay2 = await AlertService.process_delivery(
            test_session,
            d_retry_id,
            now_utc=t0 + timedelta(seconds=60),
            webhook_transport=retry_transport,
            resolver=_public_resolver,
        )
        assert delay2 == 300
        delay3 = await AlertService.process_delivery(
            test_session,
            d_retry_id,
            now_utc=t0 + timedelta(seconds=360),
            webhook_transport=retry_transport,
            resolver=_public_resolver,
        )
        assert delay3 is None
        d_retry = (
            await test_session.execute(
                select(NotificationDelivery).where(NotificationDelivery.id == d_retry_id)
            )
        ).scalar_one()
        assert d_retry.status == "sent"
        assert d_retry.attempts == 3
        assert d_retry.last_status_code == 200

        # 3. 400 Bad Request (non-429 4xx) -> immediate failed after 1 attempt
        d_4xx_id = await _new_delivery()
        delay_4xx = await AlertService.process_delivery(
            test_session,
            d_4xx_id,
            now_utc=t0,
            webhook_transport=httpx.MockTransport(lambda _r: httpx.Response(400)),
            resolver=_public_resolver,
        )
        assert delay_4xx is None
        d_4xx = (
            await test_session.execute(
                select(NotificationDelivery).where(NotificationDelivery.id == d_4xx_id)
            )
        ).scalar_one()
        assert d_4xx.status == "failed"
        assert d_4xx.attempts == 1
        assert d_4xx.last_status_code == 400

        # 4. 302 redirect rejected without following
        d_3xx_id = await _new_delivery()
        delay_3xx = await AlertService.process_delivery(
            test_session,
            d_3xx_id,
            now_utc=t0,
            webhook_transport=httpx.MockTransport(
                lambda _r: httpx.Response(302, headers={"Location": "http://127.0.0.1/evil"})
            ),
            resolver=_public_resolver,
        )
        assert delay_3xx is None
        d_3xx = (
            await test_session.execute(
                select(NotificationDelivery).where(NotificationDelivery.id == d_3xx_id)
            )
        ).scalar_one()
        assert d_3xx.status == "failed"
        assert d_3xx.last_error == "redirect_rejected_302"

        # 5. DNS rebind SSRF at send time (loopback / metadata IP)
        d_rebind_id = await _new_delivery()
        delay_rebind = await AlertService.process_delivery(
            test_session,
            d_rebind_id,
            now_utc=t0,
            webhook_transport=retry_transport,
            resolver=lambda _h, _p: ["169.254.169.254"],
        )
        assert delay_rebind is None
        d_rebind = (
            await test_session.execute(
                select(NotificationDelivery).where(NotificationDelivery.id == d_rebind_id)
            )
        ).scalar_one()
        assert d_rebind.status == "failed"
        assert d_rebind.last_error is not None and d_rebind.last_error.startswith("ssrf:")

        # Rotate secret increments secret_version
        rot = await client.post(f"/api/v1/alerts/channels/{ch_id}/rotate-secret", headers=headers)
        assert rot.status_code == 200
        assert rot.json()["data"]["secret_version"] == 2
        assert rot.json()["data"]["signing_secret"] != signing_secret
    finally:
        _clear_overrides(client)


@pytest.mark.asyncio
async def test_email_delivery_account_only_disabled_503_and_daily_cap(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    """Verify email channel requires EMAIL_PROVIDER=smtp (503 when none), sends to account email, caps 5/day."""
    headers = await _auth_headers(client, "alerts_email_user@example.com")

    # Rejects email channel creation when email is unconfigured (503)
    disabled_cfg = get_settings().model_copy(update={"EMAIL_PROVIDER": "none", "EMAIL_FROM": None})
    _set_overrides(client, settings_override=disabled_cfg)
    try:
        r_disabled = await client.post(
            "/api/v1/alerts/channels", json={"kind": "email"}, headers=headers
        )
        assert r_disabled.status_code == 503
        assert r_disabled.json()["error"]["code"] == "EMAIL_NOT_CONFIGURED"
    finally:
        _clear_overrides(client)

    # Enable SMTP config + FakeEmailSender
    smtp_cfg = get_settings().model_copy(
        update={
            "EMAIL_PROVIDER": "smtp",
            "SMTP_HOST": "smtp.example.com",
            "EMAIL_FROM": "alerts@foliopilot.local",
        }
    )
    fake_sender = FakeEmailSender()
    _set_overrides(client, settings_override=smtp_cfg, email_sender=fake_sender)
    try:
        rc = await client.post(
            "/api/v1/alerts/channels", json={"kind": "email", "enabled": True}, headers=headers
        )
        assert rc.status_code == 201
        ch_id = UUID(str(rc.json()["data"]["channel"]["id"]))

        # Test channel sends to account email only
        rt = await client.post(f"/api/v1/alerts/channels/{ch_id}/test", headers=headers)
        assert rt.status_code == 200
        assert rt.json()["data"]["status"] == "sent"
        assert len(fake_sender.sent) == 1
        assert fake_sender.sent[0].to_email == "alerts_email_user@example.com"

        # Enforce 5/day cap during evaluation: test delivery already used 1/5 today!
        ch_row = (
            await test_session.execute(select(AlertChannel).where(AlertChannel.id == ch_id))
        ).scalar_one()
        user_uuid = ch_row.user_id

        # Create 5 off-track goals + rules so 5 more notifications try to dispatch in same UTC day
        for i in range(5):
            rg = await client.post(
                "/api/v1/goals",
                json={
                    "name": f"CapGoal {i}",
                    "target_amount": "5000000.00",
                    "target_date": _future_goal_date(),
                    "manual_current_value": "100.00",
                    "manual_monthly_sip": "10.00",
                    "portfolio_ids": [],
                    "sip_ids": [],
                },
                headers=headers,
            )
            assert rg.status_code == 201
            gid = str(rg.json()["data"]["id"])
            rr = await client.post(
                "/api/v1/alerts/rules",
                json={"rule_type": "GOAL_OFF_TRACK", "goal_id": gid},
                headers=headers,
            )
            assert rr.status_code == 201

        now_dt = datetime.now(UTC)
        summary, pending_ids = await AlertService.evaluate_user_alerts(
            test_session,
            user_id=user_uuid,
            now_utc=now_dt,
            settings=smtp_cfg,
            enqueue_delivery=False,
        )
        assert summary.notifications_created == 5
        # Only 4 pending deliveries created because 1/5 was already used today -> 5th is suppressed!
        assert len(pending_ids) == 4
        suppressed = (
            (
                await test_session.execute(
                    select(NotificationDelivery).where(
                        NotificationDelivery.channel_id == ch_id,
                        NotificationDelivery.status == "suppressed",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(suppressed) == 1
        assert suppressed[0].last_error == "daily_email_cap_reached"
    finally:
        _clear_overrides(client)


@pytest.mark.asyncio
async def test_ownership_404_and_401_matrix(client: AsyncClient) -> None:
    """User B gets 404 on every User A alert rule, notification, and channel route; unauth gets 401."""
    headers_a = await _auth_headers(client, "owner_a@example.com")
    headers_b = await _auth_headers(client, "other_b@example.com")

    rg = await client.post(
        "/api/v1/goals",
        json={
            "name": "Owner Goal",
            "target_amount": "1000000.00",
            "target_date": _future_goal_date(),
            "manual_current_value": "100.00",
            "manual_monthly_sip": "10.00",
            "portfolio_ids": [],
            "sip_ids": [],
        },
        headers=headers_a,
    )
    assert rg.status_code == 201
    goal_id = str(rg.json()["data"]["id"])
    rr = await client.post(
        "/api/v1/alerts/rules",
        json={"rule_type": "GOAL_OFF_TRACK", "goal_id": goal_id},
        headers=headers_a,
    )
    rule_id = str(rr.json()["data"]["id"])

    _set_overrides(client, resolver=_public_resolver)
    try:
        rc = await client.post(
            "/api/v1/alerts/channels",
            json={"kind": "webhook", "url": "https://hooks.example.com/owner"},
            headers=headers_a,
        )
        ch_id = str(rc.json()["data"]["channel"]["id"])
    finally:
        _clear_overrides(client)

    await client.post("/api/v1/alerts/evaluate", headers=headers_a)
    notifs = (await client.get("/api/v1/alerts/notifications", headers=headers_a)).json()["data"][
        "items"
    ]
    notif_id = notifs[0]["id"]

    # User B receives 404 on all User A alert resources
    routes_b: list[tuple[str, str, dict[str, Any] | None]] = [
        ("PATCH", f"/api/v1/alerts/rules/{rule_id}", {"enabled": False}),
        ("DELETE", f"/api/v1/alerts/rules/{rule_id}", None),
        ("POST", f"/api/v1/alerts/notifications/{notif_id}/read", None),
        ("DELETE", f"/api/v1/alerts/notifications/{notif_id}", None),
        ("PATCH", f"/api/v1/alerts/channels/{ch_id}", {"enabled": False}),
        ("DELETE", f"/api/v1/alerts/channels/{ch_id}", None),
        ("POST", f"/api/v1/alerts/channels/{ch_id}/rotate-secret", None),
        ("POST", f"/api/v1/alerts/channels/{ch_id}/test", None),
    ]
    for method, path, body in routes_b:
        res_b = await client.request(method, path, json=body, headers=headers_b)
        assert res_b.status_code == 404, f"{method} {path} returned {res_b.status_code}"
        res_unauth = await client.request(method, path, json=body)
        assert res_unauth.status_code == 401

    # Top-level unauthenticated checks
    for method, path in (
        ("GET", "/api/v1/alerts/rules"),
        ("GET", "/api/v1/alerts/notifications"),
        ("GET", "/api/v1/alerts/notifications/unread-count"),
        ("GET", "/api/v1/alerts/channels"),
        ("GET", "/api/v1/alerts/status"),
        ("POST", "/api/v1/alerts/evaluate"),
    ):
        r = await client.request(method, path)
        assert r.status_code == 401


@pytest.mark.asyncio
async def test_limits_pruning_rate_limits_sentinel_logs_and_bounded_queries(
    client: AsyncClient, test_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    """Verify rule/webhook caps (409), 500 notif pruning, 429 Retry-After, no-secret logs, bounded SQL."""
    headers = await _auth_headers(client, "limits_user@example.com")

    # 1. Max 3 webhooks -> 4th gets 409
    _set_overrides(
        client,
        resolver=_public_resolver,
        webhook_transport=httpx.MockTransport(lambda _r: httpx.Response(200)),
    )
    secrets_seen: list[str] = []
    secret_url_path = "/secret_token_never_log_me"
    try:
        for i in range(MAX_WEBHOOKS_PER_USER):
            rc = await client.post(
                "/api/v1/alerts/channels",
                json={"kind": "webhook", "url": f"https://hooks.example.com/{i}{secret_url_path}"},
                headers=headers,
            )
            assert rc.status_code == 201
            secrets_seen.append(str(rc.json()["data"]["signing_secret"]))

        rc4 = await client.post(
            "/api/v1/alerts/channels",
            json={"kind": "webhook", "url": "https://hooks.example.com/4th"},
            headers=headers,
        )
        assert rc4.status_code == 409
        assert rc4.json()["error"]["code"] == "CHANNEL_LIMIT_REACHED"

        # Rate limit test channel: 5/hr -> 6th returns 429 with Retry-After
        ch_id = (await client.get("/api/v1/alerts/channels", headers=headers)).json()["data"][
            "items"
        ][0]["id"]
        for _ in range(ALERT_CHANNEL_TEST_PER_HOUR):
            r_ok = await client.post(f"/api/v1/alerts/channels/{ch_id}/test", headers=headers)
            assert r_ok.status_code == 200
        r_rl = await client.post(f"/api/v1/alerts/channels/{ch_id}/test", headers=headers)
        assert r_rl.status_code == 429
        assert "Retry-After" in r_rl.headers
    finally:
        _clear_overrides(client)

    # Assert secrets & full webhook path token never leaked to structured logs
    captured = capsys.readouterr()
    log_text = captured.out + captured.err
    assert secret_url_path not in log_text
    for sec in secrets_seen:
        assert sec not in log_text

    # 2. Max 30 rules -> 31st gets 409
    port_ids: list[str] = []
    for i in range(15):
        rp = await client.post("/api/v1/portfolios", json={"name": f"LimPort {i}"}, headers=headers)
        pid = str(rp.json()["data"]["id"])
        port_ids.append(pid)
        for payload in (
            {"rule_type": "DRIFT_ABOVE", "portfolio_id": pid, "threshold_pct": "5.00"},
            {"rule_type": "SIP_DELAYED", "portfolio_id": pid},
        ):
            rr = await client.post("/api/v1/alerts/rules", json=payload, headers=headers)
            assert rr.status_code == 201

    assert MAX_ALERT_RULES_PER_USER == 30
    rg = await client.post(
        "/api/v1/goals",
        json={
            "name": "31st Rule Goal",
            "target_amount": "100000.00",
            "target_date": "2027-01-01",
            "manual_current_value": "1000.00",
            "manual_monthly_sip": "100.00",
            "portfolio_ids": [],
            "sip_ids": [],
        },
        headers=headers,
    )
    gid = str(rg.json()["data"]["id"])
    rr31 = await client.post(
        "/api/v1/alerts/rules",
        json={"rule_type": "GOAL_OFF_TRACK", "goal_id": gid},
        headers=headers,
    )
    assert rr31.status_code == 409
    assert rr31.json()["error"]["code"] == "ALERT_RULE_LIMIT_REACHED"

    # 3. Rate limit manual evaluate: 3/hr -> 4th gets 429 Retry-After
    for _ in range(ALERT_EVALUATE_MANUAL_PER_HOUR):
        rev = await client.post("/api/v1/alerts/evaluate", headers=headers)
        assert rev.status_code == 200
    rev_rl = await client.post("/api/v1/alerts/evaluate", headers=headers)
    assert rev_rl.status_code == 429
    assert "Retry-After" in rev_rl.headers

    # 4. Prune notifications > 500 keeps newest 500
    user_uuid = (await test_session.execute(select(AlertRule.user_id).limit(1))).scalar_one()
    base_dt = datetime(2026, 1, 1, tzinfo=UTC)
    test_session.add_all(
        [
            Notification(
                user_id=user_uuid,
                title=f"Prune {i}",
                body="Body",
                severity="info",
                created_at=base_dt + timedelta(seconds=i),
            )
            for i in range(MAX_NOTIFICATIONS_PER_USER + 10)
        ]
    )
    await test_session.commit()
    from app.repositories.alerts import AlertRepository

    await AlertRepository.prune_notifications(
        test_session, user_uuid, keep_max=MAX_NOTIFICATIONS_PER_USER
    )
    await test_session.commit()
    remaining = (
        (await test_session.execute(select(Notification).where(Notification.user_id == user_uuid)))
        .scalars()
        .all()
    )
    assert len(remaining) == MAX_NOTIFICATIONS_PER_USER

    # 5. Bounded SQL query count during evaluate_user_alerts across 15+ portfolios (no per-rule N+1)
    query_count = 0

    def _count_queries(*_args: Any, **_kwargs: Any) -> None:
        nonlocal query_count
        query_count += 1

    test_sync = test_session.get_bind()
    event.listen(test_sync, "before_cursor_execute", _count_queries)
    try:
        await AlertService.evaluate_user_alerts(
            test_session,
            user_id=user_uuid,
            now_utc=datetime(2026, 11, 15, tzinfo=UTC),
            settings=get_settings(),
            enqueue_delivery=False,
        )
    finally:
        event.remove(test_sync, "before_cursor_execute", _count_queries)
    # 30 rules across 15 portfolios should take far fewer than 40 SQL statements (constant batch loaders)
    assert query_count <= 35, f"Too many SQL queries ({query_count}) for 30 rules"
