"""Unit tests for SSRF URL validator, HMAC webhook signing, secret derivation, and retry schedule."""

import hashlib
import hmac
from uuid import UUID

import pytest

from app.core.errors import WebhookUrlInvalidError
from app.services.webhook import (
    derive_channel_secret,
    get_retry_delay_seconds,
    sign_webhook_payload,
    validate_webhook_url,
)


def _public_resolver(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


def test_webhook_url_ssrf_blocking() -> None:
    """Reject loopback, private, link-local, metadata v4/v6, IPv4-mapped v6, userinfo, scheme, port."""
    bad_urls = [
        "http://hooks.example.com/hook",  # non-https in production
        "https://hooks.example.com:8443/hook",  # non-443 in production
        "https://user:pass@hooks.example.com/hook",  # userinfo
        "https://127.0.0.1/hook",
        "https://10.0.0.5/hook",
        "https://172.16.0.1/hook",
        "https://192.168.1.1/hook",
        "https://169.254.169.254/latest/meta-data/",
        "https://[fd00:ec2::254]/latest/meta-data/",
        "https://[::1]/hook",
        "https://[::ffff:127.0.0.1]/hook",
        "https://[::ffff:169.254.169.254]/hook",
        "https://localhost/hook",
        "https://metadata.google.internal/computeMetadata/v1/",
    ]
    for url in bad_urls:
        with pytest.raises(WebhookUrlInvalidError):
            validate_webhook_url(url, environment="production", resolver=_public_resolver)

    # Hostname resolving to private IP must be rejected even if hostname looks public
    with pytest.raises(WebhookUrlInvalidError):
        validate_webhook_url(
            "https://rebind.example.com/hook",
            environment="production",
            resolver=lambda _h, _p: ["93.184.216.34", "10.0.0.2"],
        )

    # Public HTTPS port 443 succeeds in production
    ok = validate_webhook_url(
        "https://hooks.example.com/alert",
        environment="production",
        resolver=_public_resolver,
    )
    assert ok.host == "hooks.example.com"
    assert ok.port == 443

    # Development allows http & custom port ONLY for public/non-private resolved IPs
    ok_dev = validate_webhook_url(
        "http://dev-sink.example.com:8080/hook",
        environment="development",
        resolver=_public_resolver,
    )
    assert ok_dev.port == 8080


def test_webhook_secret_derivation_and_hmac_known_answer() -> None:
    """Known-answer test for derive_channel_secret and X-FolioPilot-Signature."""
    master_key = "test-master-signing-key-32chars-minimum"
    ch_id = UUID("88888888-8888-8888-8888-888888888884")
    s1 = derive_channel_secret(master_key, ch_id, 1)
    s1_repeat = derive_channel_secret(master_key, ch_id, 1)
    s2 = derive_channel_secret(master_key, ch_id, 2)

    assert s1 == s1_repeat
    assert s1 != s2

    ts = 1764400000
    body = b'{"event":"alert.test","title":"Hello"}'
    header = sign_webhook_payload(s1, ts, body)

    expected_secret = hmac.new(
        master_key.encode(), f"{ch_id}:1".encode(), hashlib.sha256
    ).hexdigest()
    expected_sig = hmac.new(
        expected_secret.encode(), f"{ts}.".encode() + body, hashlib.sha256
    ).hexdigest()
    assert header == f"t={ts},v1={expected_sig}"


def test_webhook_retry_schedule_delays() -> None:
    """Verify backoff schedule 60s, 300s, and exhaustion after max attempts (3)."""
    assert get_retry_delay_seconds(1) == 60
    assert get_retry_delay_seconds(2) == 300
    assert get_retry_delay_seconds(3) is None
