"""Webhook SSRF URL validator, HMAC signing, retry schedule helpers, and safe HTTP delivery."""

import hashlib
import hmac
import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from app.core.constants import (
    ALERT_DELIVERY_MAX_ATTEMPTS,
    ALERT_RETRY_DELAYS_SECONDS,
    WEBHOOK_TIMEOUT_SECONDS,
)
from app.core.errors import WebhookUrlInvalidError
from app.core.logging import get_logger

logger = get_logger("services.webhook")

ResolverFn = Callable[[str, int], list[str]]

_BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
    }
)
_CLOUD_METADATA_V4 = ipaddress.IPv4Address("169.254.169.254")
_CLOUD_METADATA_V6 = ipaddress.IPv6Address("fd00:ec2::254")


@dataclass(frozen=True)
class ValidatedWebhookTarget:
    """Validated safe webhook URL metadata (never logged with path/query outside host)."""

    normalized_url: str
    host: str
    port: int
    resolved_ips: tuple[str, ...]


def default_dns_resolver(host: str, port: int) -> list[str]:
    """Resolve hostname via stdlib getaddrinfo into deduplicated IP strings."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebhookUrlInvalidError(
            "Webhook hostname could not be resolved.",
            details={"reason": "dns_resolution_failed", "host": host},
        ) from exc
    ips: list[str] = []
    seen: set[str] = set()
    for _fam, _kind, _proto, _canon, sockaddr in infos:
        raw_ip = str(sockaddr[0]).split("%")[0]
        if raw_ip not in seen:
            seen.add(raw_ip)
            ips.append(raw_ip)
    return ips


def _is_disallowed_ip(addr_str: str) -> str | None:
    """Return rejection reason if IP (or its mapped IPv4) is unsafe for SSRF, else None."""
    cleaned = addr_str.strip().strip("[]").split("%")[0]
    try:
        ip = ipaddress.ip_address(cleaned)
    except ValueError:
        return "invalid_ip_address"

    candidates: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = [ip]
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        candidates.append(ip.ipv4_mapped)

    for cand in candidates:
        if cand == _CLOUD_METADATA_V4 or cand == _CLOUD_METADATA_V6:
            return "metadata_address_blocked"
        if cand.is_loopback:
            return "loopback_address_blocked"
        if cand.is_private:
            return "private_address_blocked"
        if cand.is_link_local:
            return "link_local_address_blocked"
        if cand.is_multicast:
            return "multicast_address_blocked"
        if cand.is_reserved:
            return "reserved_address_blocked"
        if cand.is_unspecified:
            return "unspecified_address_blocked"
        if not cand.is_global:
            return "non_global_address_blocked"
    return None


def validate_webhook_url(
    raw_url: str,
    *,
    environment: str,
    resolver: ResolverFn | None = None,
) -> ValidatedWebhookTarget:
    """Validate scheme, credentials, port, hostname, and ALL resolved DNS IPs (IPv4 & IPv6).

    In production/staging (non-development): HTTPS and port 443 only.
    In development: http or https and any valid TCP port 1..65535.
    """
    trimmed = raw_url.strip()
    if not trimmed or any(c.isspace() for c in trimmed):
        raise WebhookUrlInvalidError(
            "Webhook URL must be a single non-empty URL without whitespace.",
            details={"reason": "invalid_whitespace"},
        )

    try:
        parsed = urlsplit(trimmed)
    except ValueError as exc:
        raise WebhookUrlInvalidError(
            "Malformed webhook URL.",
            details={"reason": "malformed_url"},
        ) from exc

    is_dev = (environment or "").strip().lower() == "development"
    scheme = parsed.scheme.lower()
    if is_dev:
        if scheme not in ("https", "http"):
            raise WebhookUrlInvalidError(
                "Webhook URL must use https:// (or http:// in development).",
                details={"reason": "invalid_scheme"},
            )
    else:
        if scheme != "https":
            raise WebhookUrlInvalidError(
                "Webhook URL must use https:// outside development mode.",
                details={"reason": "https_required"},
            )

    if parsed.username is not None or parsed.password is not None:
        raise WebhookUrlInvalidError(
            "Webhook URL cannot contain username or password credentials.",
            details={"reason": "credentials_not_allowed"},
        )

    if parsed.fragment:
        raise WebhookUrlInvalidError(
            "Webhook URL cannot include a fragment.",
            details={"reason": "fragment_not_allowed"},
        )

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise WebhookUrlInvalidError(
            "Webhook URL is missing a hostname.",
            details={"reason": "missing_host"},
        )

    if host in _BLOCKED_HOSTNAMES or host.endswith(".localhost") or host.endswith(".local"):
        raise WebhookUrlInvalidError(
            "Webhook hostname points to a local or metadata host.",
            details={"reason": "blocked_hostname", "host": host},
        )

    try:
        explicit_port = parsed.port
    except ValueError as exc:
        raise WebhookUrlInvalidError(
            "Webhook URL specifies an invalid port.",
            details={"reason": "invalid_port"},
        ) from exc

    port = explicit_port if explicit_port is not None else (443 if scheme == "https" else 80)
    if not is_dev and port != 443:
        raise WebhookUrlInvalidError(
            "Webhook URL must use port 443 outside development mode.",
            details={"reason": "port_443_required", "port": port},
        )

    resolve_fn = resolver or default_dns_resolver

    # Direct IP literal check before DNS resolver
    try:
        ipaddress.ip_address(host.strip("[]"))
        ip_list = [host.strip("[]")]
    except ValueError:
        ip_list = resolve_fn(host, port)

    if not ip_list:
        raise WebhookUrlInvalidError(
            "Webhook hostname resolved to zero addresses.",
            details={"reason": "empty_dns_result", "host": host},
        )

    for ip_str in ip_list:
        rejection = _is_disallowed_ip(ip_str)
        if rejection is not None:
            raise WebhookUrlInvalidError(
                "Webhook URL resolves to a blocked network address.",
                details={"reason": rejection, "host": host},
            )

    return ValidatedWebhookTarget(
        normalized_url=trimmed,
        host=host,
        port=port,
        resolved_ips=tuple(ip_list),
    )


def derive_channel_secret(signing_key: str, channel_id: UUID | str, secret_version: int) -> str:
    """Derive deterministic per-channel HMAC secret without storing channel secrets in DB."""
    msg = f"{channel_id}:{secret_version}".encode()
    return hmac.new(signing_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def sign_webhook_payload(secret: str, timestamp_unix: int, body_bytes: bytes) -> str:
    """Return X-FolioPilot-Signature header value: t=<unix>,v1=<hex HMAC-SHA256>."""
    signed_material = f"{timestamp_unix}.".encode() + body_bytes
    sig = hmac.new(secret.encode("utf-8"), signed_material, hashlib.sha256).hexdigest()
    return f"t={timestamp_unix},v1={sig}"


def get_retry_delay_seconds(failed_attempt_number: int) -> int | None:
    """Return retry delay in seconds (60, 300, 1800) if further attempts remain, else None.

    When failed_attempt_number is 1..ALERT_DELIVERY_MAX_ATTEMPTS - 1, returns backoff
    delay before the next attempt.
    """
    if failed_attempt_number < 1 or failed_attempt_number >= ALERT_DELIVERY_MAX_ATTEMPTS:
        return None
    idx = min(failed_attempt_number - 1, len(ALERT_RETRY_DELAYS_SECONDS) - 1)
    return ALERT_RETRY_DELAYS_SECONDS[idx]


@dataclass(frozen=True)
class WebhookSendOutcome:
    """Sanitized result of a single HTTP POST delivery attempt."""

    delivered: bool
    status_code: int | None
    permanent_failure: bool
    error_reason: str | None


async def post_signed_webhook(
    *,
    url: str,
    payload_bytes: bytes,
    signing_key: str,
    channel_id: UUID,
    secret_version: int,
    timestamp_unix: int,
    environment: str,
    resolver: ResolverFn | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> WebhookSendOutcome:
    """Re-validate DNS immediately pre-send and POST signed payload without following redirects."""
    try:
        target = validate_webhook_url(url, environment=environment, resolver=resolver)
    except WebhookUrlInvalidError as exc:
        reason = "ssrf_blocked"
        if isinstance(exc.details, dict) and "reason" in exc.details:
            reason = f"ssrf:{exc.details['reason']}"
        logger.warning("webhook_ssrf_blocked_pre_send", reason=reason)
        return WebhookSendOutcome(
            delivered=False,
            status_code=None,
            permanent_failure=True,
            error_reason=reason,
        )

    if (environment or "").strip().lower() == "production" and (
        not signing_key
        or signing_key.startswith("dev-foliopilot-webhook-signing-key")
        or len(signing_key) < 32
    ):
        logger.warning("webhook_signing_key_unconfigured_in_production")
        return WebhookSendOutcome(
            delivered=False,
            status_code=None,
            permanent_failure=True,
            error_reason="webhook_signing_key_not_configured",
        )

    secret = derive_channel_secret(signing_key, channel_id, secret_version)
    sig_header = sign_webhook_payload(secret, timestamp_unix, payload_bytes)
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "FolioPilot-Alerts/1.0",
        "X-FolioPilot-Signature": sig_header,
    }

    client_kwargs: dict[str, Any] = {
        "follow_redirects": False,
        "timeout": httpx.Timeout(WEBHOOK_TIMEOUT_SECONDS),
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            async with client.stream(
                "POST", target.normalized_url, content=payload_bytes, headers=headers
            ) as resp:
                # Never read response body beyond status code.
                status_code = int(resp.status_code)
    except httpx.TimeoutException:
        logger.warning("webhook_delivery_timeout", host=target.host)
        return WebhookSendOutcome(
            delivered=False,
            status_code=None,
            permanent_failure=False,
            error_reason="request_timeout",
        )
    except httpx.HTTPError as exc:
        logger.warning(
            "webhook_delivery_transport_error", host=target.host, exc_type=type(exc).__name__
        )
        return WebhookSendOutcome(
            delivered=False,
            status_code=None,
            permanent_failure=False,
            error_reason=f"transport_error:{type(exc).__name__}",
        )

    if 200 <= status_code < 300:
        return WebhookSendOutcome(
            delivered=True,
            status_code=status_code,
            permanent_failure=False,
            error_reason=None,
        )

    if 300 <= status_code < 400:
        logger.warning("webhook_redirect_rejected", host=target.host, status_code=status_code)
        return WebhookSendOutcome(
            delivered=False,
            status_code=status_code,
            permanent_failure=True,
            error_reason=f"redirect_rejected_{status_code}",
        )

    # 4xx other than 429 fails immediately (non-retriable).
    if 400 <= status_code < 500 and status_code != 429:
        logger.warning("webhook_permanent_client_error", host=target.host, status_code=status_code)
        return WebhookSendOutcome(
            delivered=False,
            status_code=status_code,
            permanent_failure=True,
            error_reason=f"http_client_error_{status_code}",
        )

    # 429 or 5xx is retriable
    logger.warning("webhook_retryable_status", host=target.host, status_code=status_code)
    return WebhookSendOutcome(
        delivered=False,
        status_code=status_code,
        permanent_failure=False,
        error_reason=f"http_status_{status_code}",
    )
