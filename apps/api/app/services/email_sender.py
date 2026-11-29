"""Injectable email delivery interface using stdlib smtplib via asyncio.to_thread."""

import asyncio
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage as MimeEmailMessage
from typing import Protocol

from app.core.config import Settings


@dataclass(frozen=True)
class EmailPayload:
    """Single outbound notification email to account owner only."""

    to_email: str
    from_email: str
    subject: str
    body_text: str


class EmailSender(Protocol):
    """Protocol implemented by SmtpEmailSender and test FakeEmailSender."""

    async def send(self, email: EmailPayload) -> None:
        """Deliver one email asynchronously."""


class SmtpEmailSender:
    """Stdlib smtplib email sender executed off the event loop via thread executor."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str | None = None,
        password: str | None = None,
        use_tls: bool = True,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._use_tls = use_tls
        self._timeout = timeout_seconds

    def _send_sync(self, email: EmailPayload) -> None:
        msg = MimeEmailMessage()
        msg["From"] = email.from_email
        msg["To"] = email.to_email
        msg["Subject"] = email.subject
        msg.set_content(email.body_text)

        with smtplib.SMTP(self._host, self._port, timeout=self._timeout) as smtp:
            if self._use_tls:
                smtp.starttls()
            if self._username:
                smtp.login(self._username, self._password or "")
            smtp.send_message(msg)

    async def send(self, email: EmailPayload) -> None:
        await asyncio.to_thread(self._send_sync, email)


@dataclass
class FakeEmailSender:
    """Deterministic fake email sender for offline tests."""

    sent: list[EmailPayload] = field(default_factory=list)
    fail_with: Exception | None = None

    async def send(self, email: EmailPayload) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(email)


def build_email_sender(settings: Settings) -> EmailSender | None:
    """Construct configured EmailSender or return None when email is disabled."""
    if not settings.email_configured or not settings.SMTP_HOST or settings.SMTP_PORT is None:
        return None
    return SmtpEmailSender(
        host=settings.SMTP_HOST,
        port=settings.SMTP_PORT,
        username=settings.SMTP_USERNAME,
        password=settings.SMTP_PASSWORD,
        use_tls=settings.SMTP_USE_TLS,
    )
