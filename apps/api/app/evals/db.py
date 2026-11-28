"""Isolated evaluation database and Redis lifecycle management.

Enforces strict safety gates:
- Database name MUST end with '_eval' and never match dev or test database names.
- Redis URL MUST use database index 2 and only flushes index 2.
- Recreates the eval database from scratch, runs Alembic migrations to head, and disposes cleanly.
"""

import asyncio
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import redis.asyncio as redis_async
from alembic.config import Config
from sqlalchemy import make_url, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from alembic import command
from app.core.config import Settings, get_settings

API_ROOT = Path(__file__).resolve().parent.parent.parent
EVALS_DIR = API_ROOT / "evals"
DEFAULT_EVAL_DB_NAME = "foliopilot_eval"


class EvalSafetyError(RuntimeError):
    """Raised when evaluation database or Redis safety gates are violated."""


def derive_eval_database_url(settings: Settings | None = None) -> str:
    """Resolve the evaluation database URL from EVAL_DATABASE_URL or DATABASE_URL."""
    cfg = settings or get_settings()
    if cfg.EVAL_DATABASE_URL and cfg.EVAL_DATABASE_URL.strip():
        return cfg.EVAL_DATABASE_URL.strip()
    base_url = make_url(cfg.DATABASE_URL)
    return base_url.set(database=DEFAULT_EVAL_DB_NAME).render_as_string(hide_password=False)


def derive_eval_redis_url(settings: Settings | None = None) -> str:
    """Resolve evaluation Redis URL from EVAL_REDIS_URL or REDIS_URL with db index 2."""
    cfg = settings or get_settings()
    if cfg.EVAL_REDIS_URL and cfg.EVAL_REDIS_URL.strip():
        return cfg.EVAL_REDIS_URL.strip()
    parsed = urlparse(cfg.REDIS_URL)
    return urlunparse(parsed._replace(path="/2"))


def _validate_eval_db_url(raw_url: str, settings: Settings) -> URL:
    """Validate that eval DB URL ends with '_eval' and differs from dev/test DBs."""
    parsed = make_url(raw_url)
    db_name = parsed.database or ""
    if not db_name.endswith("_eval"):
        raise EvalSafetyError(
            f"SAFETY REFUSAL: Evaluation database name '{db_name}' must end with '_eval'."
        )
    dev_db = make_url(settings.DATABASE_URL).database
    test_db = make_url(settings.TEST_DATABASE_URL).database
    if db_name == dev_db or db_name == test_db:
        raise EvalSafetyError(
            f"SAFETY REFUSAL: Evaluation database '{db_name}' must not match dev or test databases."
        )
    if not db_name.replace("_", "").isalnum():
        raise EvalSafetyError(
            f"SAFETY REFUSAL: Unsafe characters in evaluation database name '{db_name}'."
        )
    return parsed


def _validate_eval_redis_url(redis_url: str) -> int:
    """Validate that EVAL_REDIS_URL targets Redis database index 2."""
    parsed = urlparse(redis_url)
    path_idx = parsed.path.lstrip("/")
    if path_idx != "2":
        raise EvalSafetyError(
            f"SAFETY REFUSAL: EVAL_REDIS_URL must point to Redis database index 2 (got '{redis_url}')."
        )
    return 2


def validate_eval_gates(settings: Settings | None = None) -> tuple[str, str]:
    """Validate both eval DB and eval Redis isolation gates, returning (db_url, redis_url)."""
    cfg = settings or get_settings()
    eval_db_url = derive_eval_database_url(cfg)
    eval_redis_url = derive_eval_redis_url(cfg)
    _validate_eval_db_url(eval_db_url, cfg)
    _validate_eval_redis_url(eval_redis_url)
    return eval_db_url, eval_redis_url


def _run_alembic_upgrade(eval_db_url: str) -> None:
    """Run Alembic migrations cleanly against the target eval database."""
    ini_path = API_ROOT / "alembic.ini"
    alembic_cfg = Config(str(ini_path))
    alembic_cfg.set_main_option("sqlalchemy.url", eval_db_url)
    alembic_cfg.set_main_option("script_location", str(API_ROOT / "alembic"))
    command.upgrade(alembic_cfg, "head")


async def _drop_and_create_eval_db(eval_db_url: str, settings: Settings) -> None:
    """Drop and recreate the dedicated _eval database without touching dev or test."""
    parsed = _validate_eval_db_url(eval_db_url, settings)
    db_name = parsed.database or DEFAULT_EVAL_DB_NAME

    admin_url = parsed.set(database="postgres")
    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        async with admin_engine.connect() as conn:
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid()"
                ),
                {"name": db_name},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
            await conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        await admin_engine.dispose()

    await asyncio.to_thread(_run_alembic_upgrade, eval_db_url)


async def flush_eval_redis(redis_url: str) -> None:
    """Flush ONLY Redis db index 2 after validating the URL."""
    _validate_eval_redis_url(redis_url)
    client = redis_async.from_url(redis_url, decode_responses=True)
    try:
        await client.flushdb()
    finally:
        await client.aclose()


def create_eval_engine(eval_db_url: str, settings: Settings | None = None) -> AsyncEngine:
    """Create a NullPool async engine bound strictly to the validated _eval database."""
    cfg = settings or get_settings()
    _validate_eval_db_url(eval_db_url, cfg)
    return create_async_engine(eval_db_url, echo=False, poolclass=NullPool, future=True)


def create_eval_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Build an async session factory for eval DB operations."""
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )


async def recreate_eval_database(
    settings: Settings | None = None,
) -> tuple[str, str]:
    """Validate gates, drop & recreate eval DB, migrate to head, and flush Redis db 2."""
    cfg = settings or get_settings()
    eval_db_url, eval_redis_url = validate_eval_gates(cfg)
    await _drop_and_create_eval_db(eval_db_url, cfg)
    await flush_eval_redis(eval_redis_url)
    return eval_db_url, eval_redis_url
