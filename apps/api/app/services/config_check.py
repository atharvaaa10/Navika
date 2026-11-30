"""Production configuration validation without leaking secret or credential values."""

from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from app.core.config import DEV_DEFAULT_JWT_SECRET, DEV_DEFAULT_WEBHOOK_SIGNING_KEY, Settings

_DEV_DB_PASSWORDS = frozenset({"", "foliopilot", "postgres", "password", "changeme"})
_DEV_DB_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


@dataclass(frozen=True)
class ConfigIssue:
    """Represents a single failed production configuration check (name + safe message only)."""

    name: str
    message: str


def check_production_config(settings: Settings) -> list[ConfigIssue]:
    """Validate production deployment invariants without exposing any config values."""
    issues: list[ConfigIssue] = []

    env = (settings.ENVIRONMENT or "").strip().lower()
    if env != "production":
        issues.append(
            ConfigIssue(
                name="ENVIRONMENT",
                message="Must be set to 'production' (ensures Secure refresh cookies and disables /docs and /openapi.json).",
            )
        )

    if env == "development":
        issues.append(
            ConfigIssue(
                name="OPENAPI_DOCS",
                message="Interactive /docs, /redoc, and /openapi.json are exposed while ENVIRONMENT=development.",
            )
        )
        issues.append(
            ConfigIssue(
                name="REFRESH_COOKIE_SECURE",
                message="Refresh cookie Secure flag is disabled while ENVIRONMENT=development.",
            )
        )

    jwt_secret = settings.JWT_SECRET or ""
    if not jwt_secret or jwt_secret == DEV_DEFAULT_JWT_SECRET or len(jwt_secret) < 32:
        issues.append(
            ConfigIssue(
                name="JWT_SECRET",
                message="Must be set to a non-default secret of at least 32 characters.",
            )
        )

    webhook_key = settings.WEBHOOK_SIGNING_KEY or ""
    if not webhook_key or webhook_key == DEV_DEFAULT_WEBHOOK_SIGNING_KEY or len(webhook_key) < 32:
        issues.append(
            ConfigIssue(
                name="WEBHOOK_SIGNING_KEY",
                message="Must be set to a non-default secret of at least 32 characters.",
            )
        )

    llm_provider = (settings.LLM_PROVIDER or "").strip().lower()
    if llm_provider == "fake":
        issues.append(
            ConfigIssue(
                name="LLM_PROVIDER",
                message="Cannot use 'fake' provider in production.",
            )
        )

    emb_provider = (settings.EMBEDDING_PROVIDER or "none").strip().lower()
    if emb_provider == "fake":
        issues.append(
            ConfigIssue(
                name="EMBEDDING_PROVIDER",
                message="Cannot use 'fake' provider in production.",
            )
        )

    origins = settings.CORS_ORIGINS or []
    if not origins:
        issues.append(
            ConfigIssue(
                name="CORS_ORIGINS",
                message="Must specify at least one explicit https:// origin.",
            )
        )
    elif any(o.strip() == "*" for o in origins):
        issues.append(
            ConfigIssue(
                name="CORS_ORIGINS",
                message="Wildcard '*' is not allowed in production.",
            )
        )
    elif any(not o.strip().lower().startswith("https://") for o in origins):
        issues.append(
            ConfigIssue(
                name="CORS_ORIGINS",
                message="All configured origins must use https:// in production.",
            )
        )

    if not settings.TRUST_PROXY_HEADERS:
        issues.append(
            ConfigIssue(
                name="TRUST_PROXY_HEADERS",
                message="Must be true when deployed behind Caddy reverse proxy.",
            )
        )

    # Validate Redis password presence
    try:
        parsed_redis = urlsplit(settings.REDIS_URL or "")
        if not parsed_redis.password:
            issues.append(
                ConfigIssue(
                    name="REDIS_URL",
                    message="Must include a password for authenticated Redis.",
                )
            )
    except ValueError:
        issues.append(
            ConfigIssue(
                name="REDIS_URL",
                message="Invalid Redis URL syntax.",
            )
        )

    # Validate database credentials / host are not dev defaults
    try:
        db_url = make_url(settings.DATABASE_URL or "")
        db_pw = (db_url.password or "").strip()
        db_host = (db_url.host or "").strip().lower()
        if db_pw in _DEV_DB_PASSWORDS or len(db_pw) < 12:
            issues.append(
                ConfigIssue(
                    name="DATABASE_URL",
                    message="Database password must be non-default and at least 12 characters.",
                )
            )
        elif db_host in _DEV_DB_HOSTS:
            issues.append(
                ConfigIssue(
                    name="DATABASE_URL",
                    message="Database host must not point to local loopback in containerized production.",
                )
            )
    except Exception:
        issues.append(
            ConfigIssue(
                name="DATABASE_URL",
                message="Invalid database connection URL format.",
            )
        )

    # Validate SMTP settings if email delivery is enabled
    email_provider = (settings.EMAIL_PROVIDER or "none").strip().lower()
    if email_provider not in ("none", "smtp"):
        issues.append(
            ConfigIssue(
                name="EMAIL_PROVIDER",
                message="Must be 'none' or 'smtp'.",
            )
        )
    elif email_provider == "smtp":
        missing_smtp: list[str] = []
        if not settings.SMTP_HOST or not settings.SMTP_HOST.strip():
            missing_smtp.append("SMTP_HOST")
        if settings.SMTP_PORT is None or settings.SMTP_PORT <= 0 or settings.SMTP_PORT > 65535:
            missing_smtp.append("SMTP_PORT")
        if not settings.EMAIL_FROM or not settings.EMAIL_FROM.strip():
            missing_smtp.append("EMAIL_FROM")
        if bool(settings.SMTP_USERNAME) != bool(settings.SMTP_PASSWORD):
            missing_smtp.append("SMTP_USERNAME/SMTP_PASSWORD pair")
        if missing_smtp:
            issues.append(
                ConfigIssue(
                    name="EMAIL_SMTP",
                    message=f"Incomplete SMTP configuration: {', '.join(missing_smtp)}.",
                )
            )

    return issues
