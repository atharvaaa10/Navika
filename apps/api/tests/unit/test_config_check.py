"""Unit tests for Phase 14 production config validation (check-config CLI & rules)."""

from typing import Any

import pytest

from app.core.config import DEV_DEFAULT_JWT_SECRET, DEV_DEFAULT_WEBHOOK_SIGNING_KEY, Settings
from app.services.config_check import check_production_config


def _valid_prod_kwargs(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "ENVIRONMENT": "production",
        "JWT_SECRET": "a-very-strong-production-jwt-secret-key-at-least-32-chars",
        "WEBHOOK_SIGNING_KEY": "a-very-strong-production-webhook-signing-key-32-chars",
        "LLM_PROVIDER": "",
        "EMBEDDING_PROVIDER": "none",
        "CORS_ORIGINS": ["https://foliopilot.example.com"],
        "TRUST_PROXY_HEADERS": True,
        "REDIS_URL": "redis://:StrongRedisPass123!@redis:6379/0",
        "DATABASE_URL": "postgresql+asyncpg://fp_prod:StrongDbPass999!@db:5432/foliopilot",
        "EMAIL_PROVIDER": "none",
    }
    base.update(overrides)
    return base


def test_check_production_config_valid_passes() -> None:
    """Valid production settings produce zero issues."""
    settings = Settings(**_valid_prod_kwargs())
    assert check_production_config(settings) == []


@pytest.mark.parametrize(
    ("overrides", "expected_name"),
    [
        ({"ENVIRONMENT": "development"}, "ENVIRONMENT"),
        ({"ENVIRONMENT": "staging"}, "ENVIRONMENT"),
        ({"JWT_SECRET": "short"}, "JWT_SECRET"),
        ({"JWT_SECRET": DEV_DEFAULT_JWT_SECRET}, "JWT_SECRET"),
        ({"WEBHOOK_SIGNING_KEY": "short"}, "WEBHOOK_SIGNING_KEY"),
        ({"WEBHOOK_SIGNING_KEY": DEV_DEFAULT_WEBHOOK_SIGNING_KEY}, "WEBHOOK_SIGNING_KEY"),
        ({"LLM_PROVIDER": "fake"}, "LLM_PROVIDER"),
        ({"EMBEDDING_PROVIDER": "fake"}, "EMBEDDING_PROVIDER"),
        ({"CORS_ORIGINS": ["http://foliopilot.example.com"]}, "CORS_ORIGINS"),
        ({"CORS_ORIGINS": ["*"]}, "CORS_ORIGINS"),
        ({"CORS_ORIGINS": []}, "CORS_ORIGINS"),
        ({"TRUST_PROXY_HEADERS": False}, "TRUST_PROXY_HEADERS"),
        ({"REDIS_URL": "redis://redis:6379/0"}, "REDIS_URL"),
        (
            {"DATABASE_URL": "postgresql+asyncpg://foliopilot:foliopilot@db:5432/foliopilot"},
            "DATABASE_URL",
        ),
        (
            {
                "DATABASE_URL": "postgresql+asyncpg://fp_prod:StrongDbPass999!@localhost:5432/foliopilot"
            },
            "DATABASE_URL",
        ),
        ({"EMAIL_PROVIDER": "smtp", "SMTP_HOST": None, "EMAIL_FROM": None}, "EMAIL_SMTP"),
        (
            {
                "EMAIL_PROVIDER": "smtp",
                "SMTP_HOST": "smtp.example.com",
                "SMTP_PORT": 587,
                "EMAIL_FROM": None,
            },
            "EMAIL_SMTP",
        ),
        (
            {
                "EMAIL_PROVIDER": "smtp",
                "SMTP_HOST": "smtp.example.com",
                "SMTP_PORT": 587,
                "EMAIL_FROM": "alerts@example.com",
                "SMTP_USERNAME": "mailer",
                "SMTP_PASSWORD": None,
            },
            "EMAIL_SMTP",
        ),
    ],
)
def test_check_production_config_catches_each_rule(
    overrides: dict[str, Any], expected_name: str
) -> None:
    """Every production check fails cleanly using model_construct (bypassing pydantic model validator)."""
    base = _valid_prod_kwargs(**overrides)
    settings = Settings.model_construct(**base)
    issues = check_production_config(settings)
    names = {issue.name for issue in issues}
    assert expected_name in names

    # Ensure sensitive values are never included in issue messages
    joined = " ".join(f"{i.name}: {i.message}" for i in issues)
    for secret_like in ("StrongRedisPass123", "StrongDbPass999", "very-strong-production"):
        assert secret_like not in joined


def test_check_production_config_complete_smtp_passes() -> None:
    """Complete SMTP configuration passes without issues."""
    settings = Settings(
        **_valid_prod_kwargs(
            EMAIL_PROVIDER="smtp",
            SMTP_HOST="smtp.example.com",
            SMTP_PORT=587,
            SMTP_USERNAME="apikey",
            SMTP_PASSWORD="smtp-secret-value",
            EMAIL_FROM="alerts@foliopilot.example.com",
        )
    )
    assert check_production_config(settings) == []


def test_run_check_config_cli_never_prints_secrets(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI exits non-zero on invalid prod config and never prints secret substrings."""
    from app import cli
    from app.core.config import get_settings

    bad_jwt = "secret-sentinel-jwt-value"
    bad_db_pw = "secret-sentinel-db-pw"
    fake_settings = Settings.model_construct(
        **_valid_prod_kwargs(
            JWT_SECRET=bad_jwt,
            DATABASE_URL=f"postgresql+asyncpg://u:{bad_db_pw}@localhost:5432/foliopilot",
        )
    )
    monkeypatch.setattr(cli, "get_settings", lambda: fake_settings)
    with pytest.raises(SystemExit) as exc_info:
        cli.run_check_config()
    assert exc_info.value.code == 1

    out = capsys.readouterr().out
    assert "JWT_SECRET" in out
    assert "DATABASE_URL" in out
    assert bad_jwt not in out
    assert bad_db_pw not in out

    # Restore lru cache hygiene
    get_settings.cache_clear()
