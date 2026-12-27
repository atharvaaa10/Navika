import json
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Self

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEV_DEFAULT_JWT_SECRET = "dev-insecure-secret-key-change-in-production-min-32-chars"
DEV_DEFAULT_WEBHOOK_SIGNING_KEY = "dev-webhook-signing-key-change-in-production-min-32-chars"


class Settings(BaseSettings):
    """Application settings read from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "FolioPilot"
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = "postgresql+asyncpg://foliopilot:foliopilot@localhost:5432/foliopilot"
    REDIS_URL: str = "redis://localhost:6379/0"
    TEST_DATABASE_URL: str = (
        "postgresql+asyncpg://foliopilot:foliopilot@localhost:5432/foliopilot_test"
    )
    TEST_REDIS_URL: str = "redis://localhost:6379/1"
    CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    JWT_SECRET: str = DEV_DEFAULT_JWT_SECRET
    JWT_ALGORITHM: str = "HS256"
    LOG_LEVEL: str = "INFO"
    ACCESS_TOKEN_TTL_MINUTES: int = 15
    REFRESH_TOKEN_TTL_DAYS: int = 7
    REFRESH_GRACE_SECONDS: int = 10
    REFRESH_COOKIE_NAME: str = "fp_refresh"
    TRUST_PROXY_HEADERS: bool = False

    # AMFI & MFAPI Data Sources
    AMFI_NAV_URL: str = "https://portal.amfiindia.com/spages/NAVAll.txt"
    MFAPI_BASE_URL: str = "https://api.mfapi.in"
    FUND_SYNC_MIN_SCHEMES: int = 5000
    FUND_INACTIVE_AFTER_DAYS: int = 30
    HTTP_TIMEOUT_SECONDS: float = 30.0
    HTTP_MAX_RETRIES: int = 3
    FUND_SEARCH_RATE_LIMIT_PER_MIN: int = 60

    # AI Assistant (Phase 7)
    LLM_PROVIDER: str = "fake"  # "fake" | "openai_compat"
    LLM_BASE_URL: str | None = None
    LLM_API_KEY: str | None = None
    LLM_MODEL: str | None = None
    LLM_PRICE_INPUT_PER_MTOK: str | None = None
    LLM_PRICE_OUTPUT_PER_MTOK: str | None = None
    ASSISTANT_LOG_CONTENT: bool = False
    ASSISTANT_REQUEST_TIMEOUT_S: float = 60.0

    # Document RAG & Embeddings (Phase 8)
    EMBEDDING_PROVIDER: str = "none"  # "none" | "fake" | "openai_compat"
    EMBEDDING_BASE_URL: str | None = None
    EMBEDDING_API_KEY: str | None = None
    EMBEDDING_MODEL: str | None = None
    EMBEDDING_DIMENSIONS: int | None = None
    EMBEDDING_DOC_PREFIX: str | None = None
    EMBEDDING_QUERY_PREFIX: str | None = None
    EMBEDDING_BATCH_SIZE: int = 32
    EMBEDDING_INPUT_MAX_CHARS: int = 8000
    EMBEDDING_REQUEST_TIMEOUT_S: float = 30.0
    RETRIEVAL_MIN_COSINE: float = 0.50

    # Evaluation Harness (Phase 9)
    EVAL_DATABASE_URL: str | None = None
    EVAL_REDIS_URL: str | None = None
    EVAL_MAX_TOTAL_TOKENS: int = 300000
    EVAL_REQUEST_DELAY_MS: int = 0
    EVAL_JUDGE_ENABLED: bool = False
    EVAL_JUDGE_MODEL: str | None = None

    # Alerts, Webhooks & Email (Phase 11)
    WEBHOOK_SIGNING_KEY: str = DEV_DEFAULT_WEBHOOK_SIGNING_KEY
    EMAIL_PROVIDER: str = "none"  # "none" | "smtp"
    SMTP_HOST: str | None = None
    SMTP_PORT: int | None = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_USE_TLS: bool = True
    EMAIL_FROM: str | None = None

    @field_validator(
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LLM_PRICE_INPUT_PER_MTOK",
        "LLM_PRICE_OUTPUT_PER_MTOK",
        "EMBEDDING_BASE_URL",
        "EMBEDDING_API_KEY",
        "EMBEDDING_MODEL",
        "EMBEDDING_DOC_PREFIX",
        "EMBEDDING_QUERY_PREFIX",
        "EVAL_DATABASE_URL",
        "EVAL_REDIS_URL",
        "EVAL_JUDGE_MODEL",
        "SMTP_HOST",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "EMAIL_FROM",
        mode="before",
    )
    @classmethod
    def empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("EMBEDDING_DIMENSIONS", "SMTP_PORT", mode="before")
    @classmethod
    def parse_optional_int(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            val_str = value.strip()
            if val_str.startswith("[") and val_str.endswith("]"):
                try:
                    parsed = json.loads(val_str)
                    if isinstance(parsed, list):
                        return [str(item).strip() for item in parsed]
                except json.JSONDecodeError:
                    pass
            return [origin.strip() for origin in val_str.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(item) for item in value]
        return ["http://localhost:3000"]

    @model_validator(mode="after")
    def validate_production_security(self) -> Self:
        """Fail fast if configuration is insecure."""
        if "*" in self.CORS_ORIGINS:
            raise ValueError(
                "CORS_ORIGINS cannot contain '*' because credentials require explicit origins"
            )
        if self.ENVIRONMENT != "development":
            if (
                not self.JWT_SECRET
                or self.JWT_SECRET == DEV_DEFAULT_JWT_SECRET
                or len(self.JWT_SECRET) < 32
            ):
                raise ValueError(
                    "JWT_SECRET must be explicitly set to a secure secret of >= 32 chars "
                    f"outside development mode (current ENVIRONMENT={self.ENVIRONMENT!r})"
                )
            if (
                self.ENVIRONMENT == "production"
                and "WEBHOOK_SIGNING_KEY" in self.model_fields_set
                and (
                    not self.WEBHOOK_SIGNING_KEY
                    or self.WEBHOOK_SIGNING_KEY == DEV_DEFAULT_WEBHOOK_SIGNING_KEY
                    or len(self.WEBHOOK_SIGNING_KEY) < 32
                )
            ):
                raise ValueError(
                    "WEBHOOK_SIGNING_KEY must be explicitly set to a secure secret of >= 32 chars "
                    "in production"
                )
        if (
            self.ENVIRONMENT == "production"
            and self.LLM_PROVIDER == "fake"
            and "LLM_PROVIDER" in self.model_fields_set
        ):
            raise ValueError("LLM_PROVIDER cannot be 'fake' in production environment")
        if self.LLM_BASE_URL is not None:
            url_str = self.LLM_BASE_URL.strip().lower()
            if not (url_str.startswith("http://") or url_str.startswith("https://")):
                raise ValueError(
                    f"LLM_BASE_URL must be an http or https URL, got {self.LLM_BASE_URL!r}"
                )
        emb_provider = (self.EMBEDDING_PROVIDER or "none").strip().lower()
        if emb_provider not in ("none", "fake", "openai_compat"):
            raise ValueError(
                "EMBEDDING_PROVIDER must be one of 'none', 'fake', 'openai_compat', "
                f"got {self.EMBEDDING_PROVIDER!r}"
            )
        if self.ENVIRONMENT == "production" and emb_provider == "fake":
            raise ValueError("EMBEDDING_PROVIDER cannot be 'fake' in production environment")
        if self.EMBEDDING_BASE_URL is not None:
            emb_url = self.EMBEDDING_BASE_URL.strip().lower()
            if not (emb_url.startswith("http://") or emb_url.startswith("https://")):
                raise ValueError(
                    "EMBEDDING_BASE_URL must be an http or https URL, "
                    f"got {self.EMBEDDING_BASE_URL!r}"
                )
        if emb_provider == "openai_compat":
            if not self.EMBEDDING_MODEL or not self.EMBEDDING_MODEL.strip():
                raise ValueError(
                    "EMBEDDING_MODEL is required when EMBEDDING_PROVIDER='openai_compat'"
                )
            if not self.EMBEDDING_BASE_URL or not self.EMBEDDING_BASE_URL.strip():
                raise ValueError(
                    "EMBEDDING_BASE_URL is required when EMBEDDING_PROVIDER='openai_compat'"
                )
        if self.EMBEDDING_BATCH_SIZE < 1:
            raise ValueError("EMBEDDING_BATCH_SIZE must be >= 1")
        if self.EMBEDDING_INPUT_MAX_CHARS < 100:
            raise ValueError("EMBEDDING_INPUT_MAX_CHARS must be >= 100")
        if not (0.0 <= self.RETRIEVAL_MIN_COSINE <= 1.0):
            raise ValueError("RETRIEVAL_MIN_COSINE must be between 0.0 and 1.0")
        if self.EVAL_MAX_TOTAL_TOKENS < 1:
            raise ValueError("EVAL_MAX_TOTAL_TOKENS must be >= 1")
        if self.EVAL_REQUEST_DELAY_MS < 0:
            raise ValueError("EVAL_REQUEST_DELAY_MS must be >= 0")
        return self

    @property
    def llm_provider(self) -> str:
        return self.LLM_PROVIDER

    @property
    def llm_base_url(self) -> str | None:
        return self.LLM_BASE_URL

    @property
    def llm_api_key(self) -> str | None:
        return self.LLM_API_KEY

    @property
    def llm_model(self) -> str:
        return self.LLM_MODEL or "gpt-4o-mini"

    @property
    def llm_price_input_per_mtok(self) -> "Decimal":
        from decimal import Decimal

        return Decimal(self.LLM_PRICE_INPUT_PER_MTOK or "0.15")

    @property
    def llm_price_output_per_mtok(self) -> "Decimal":
        from decimal import Decimal

        return Decimal(self.LLM_PRICE_OUTPUT_PER_MTOK or "0.60")

    @property
    def assistant_log_content(self) -> bool:
        return self.ASSISTANT_LOG_CONTENT

    @property
    def email_configured(self) -> bool:
        """Return True when SMTP email delivery is completely configured."""
        return (
            (self.EMAIL_PROVIDER or "").strip().lower() == "smtp"
            and bool(self.SMTP_HOST and self.SMTP_HOST.strip())
            and self.SMTP_PORT is not None
            and self.SMTP_PORT > 0
            and bool(self.EMAIL_FROM and self.EMAIL_FROM.strip())
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
