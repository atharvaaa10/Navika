"""Common API dependencies for authentication, database, clock, and request context."""

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated

if TYPE_CHECKING:
    from app.ai.embeddings import EmbeddingClient
    from app.ai.llm import LLMClient
    from app.services.assistant_service import AssistantService

import redis.asyncio as redis_async
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db_session as _get_db_session
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.redis import get_redis_client as _get_redis_client
from app.models.user import User
from app.repositories.users import UserRepository
from app.services.security import decode_access_token


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency yielding an active database session."""
    async for session in _get_db_session():
        yield session


def get_redis_client() -> redis_async.Redis:
    """Dependency providing the async Redis client."""
    return _get_redis_client()


def get_clock() -> datetime:
    """Dependency providing the current UTC time. Can be overridden in tests."""
    return datetime.now(UTC)


def get_client_ip(request: Request) -> str:
    """Extract client IP respecting TRUST_PROXY_HEADERS configuration."""
    settings = get_settings()
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


def verify_csrf_origin(request: Request) -> None:
    """Reject state-changing or cookie-authenticated requests with unapproved Origin."""
    origin = request.headers.get("origin")
    if origin is not None:
        settings = get_settings()
        if origin not in settings.CORS_ORIGINS:
            raise ForbiddenError(
                "Cross-origin request rejected for security",
                code="FORBIDDEN",
            )


async def get_current_user(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> User:
    """Extract, decode, and validate the JWT Bearer access token."""
    auth_header = request.headers.get("authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise UnauthorizedError(
            "Missing or malformed Authorization header",
            code="INVALID_TOKEN",
        )

    token = auth_header[7:].strip()
    settings = get_settings()
    payload = decode_access_token(
        token,
        secret=settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )

    user_id_raw = payload.get("sub")
    if not user_id_raw:
        raise UnauthorizedError("Token missing subject claim", code="INVALID_TOKEN")

    try:
        user_id = uuid.UUID(str(user_id_raw))
    except (ValueError, TypeError) as exc:
        raise UnauthorizedError("Malformed user ID in token", code="INVALID_TOKEN") from exc

    user = await UserRepository.get_by_id(session, user_id)
    if user is None:
        raise UnauthorizedError("User does not exist", code="INVALID_TOKEN")

    if not user.is_active:
        raise ForbiddenError("User account is inactive", code="FORBIDDEN")

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_llm_client() -> "LLMClient":
    """Provide configured LLM client instance (FakeClient or OpenAICompatClient)."""
    settings = get_settings()
    if settings.llm_provider == "fake":
        from app.ai.fake import FakeClient

        return FakeClient()
    if settings.llm_provider == "openai_compat":
        from app.ai.openai_compat import OpenAICompatClient

        return OpenAICompatClient(
            base_url=settings.llm_base_url or "http://localhost:11434/v1",
            api_key=settings.llm_api_key or "sk-local-dev-mock",
            model=settings.llm_model,
        )
    from app.core.errors import AssistantNotConfiguredError

    raise AssistantNotConfiguredError("AI assistant provider is not configured.")


def get_assistant_service(
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
) -> "AssistantService":
    """Provide configured AssistantService instance."""
    from app.core.db import get_session_factory
    from app.services.assistant_service import AssistantService

    return AssistantService(
        session_factory=get_session_factory(),
        redis_client=redis_client,
        settings=get_settings(),
    )


def get_embedding_client() -> "EmbeddingClient | None":
    """Provide configured EmbeddingClient instance or None when EMBEDDING_PROVIDER='none'."""
    settings = get_settings()
    provider = (settings.EMBEDDING_PROVIDER or "none").strip().lower()
    if provider == "none":
        return None
    if provider == "fake":
        from app.ai.embeddings import FakeEmbedder

        return FakeEmbedder(
            model=settings.EMBEDDING_MODEL or "fake-hash-64",
            dimensions=settings.EMBEDDING_DIMENSIONS or 64,
            doc_prefix=settings.EMBEDDING_DOC_PREFIX,
            query_prefix=settings.EMBEDDING_QUERY_PREFIX,
            input_max_chars=settings.EMBEDDING_INPUT_MAX_CHARS,
        )
    if provider == "openai_compat":
        from app.ai.embeddings import OpenAICompatEmbedder

        return OpenAICompatEmbedder(
            base_url=settings.EMBEDDING_BASE_URL or "",
            model=settings.EMBEDDING_MODEL or "",
            api_key=settings.EMBEDDING_API_KEY,
            dimensions=settings.EMBEDDING_DIMENSIONS,
            doc_prefix=settings.EMBEDDING_DOC_PREFIX,
            query_prefix=settings.EMBEDDING_QUERY_PREFIX,
            batch_size=settings.EMBEDDING_BATCH_SIZE,
            input_max_chars=settings.EMBEDDING_INPUT_MAX_CHARS,
            timeout_s=settings.EMBEDDING_REQUEST_TIMEOUT_S,
        )
    return None
