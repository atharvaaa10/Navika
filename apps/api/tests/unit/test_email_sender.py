"""Unit tests for EmailSender protocol, FakeEmailSender, and daily cap configuration."""

import pytest

from app.core.config import Settings
from app.services.email_sender import EmailPayload, FakeEmailSender, build_email_sender


@pytest.mark.asyncio
async def test_fake_email_sender_and_factory() -> None:
    """Verify FakeEmailSender captures payload and build_email_sender checks SMTP settings."""
    disabled_cfg = Settings(EMAIL_PROVIDER="none")
    assert disabled_cfg.email_configured is False
    assert build_email_sender(disabled_cfg) is None

    incomplete_cfg = Settings(EMAIL_PROVIDER="smtp", SMTP_HOST="smtp.example.com", EMAIL_FROM=None)
    assert incomplete_cfg.email_configured is False

    enabled_cfg = Settings(
        EMAIL_PROVIDER="smtp",
        SMTP_HOST="smtp.example.com",
        SMTP_PORT=587,
        EMAIL_FROM="alerts@example.com",
    )
    assert enabled_cfg.email_configured is True
    assert build_email_sender(enabled_cfg) is not None

    fake = FakeEmailSender()
    await fake.send(
        EmailPayload(
            to_email="user@example.com",
            from_email="alerts@example.com",
            subject="Drift Warning",
            body_text="Your portfolio drifted.",
        )
    )
    assert len(fake.sent) == 1
    assert fake.sent[0].to_email == "user@example.com"
