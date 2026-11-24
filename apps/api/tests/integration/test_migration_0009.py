"""Integration tests verifying Migration 0009 assistant tables and constraints."""

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_migration_0009_tables_exist(test_session: AsyncSession) -> None:
    """Verify that assistant_conversations, assistant_messages, and assistant_requests exist."""
    query = text(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name IN ('assistant_conversations', 'assistant_messages', 'assistant_requests')
        ORDER BY table_name;
        """
    )
    result = await test_session.execute(query)
    tables = [row[0] for row in result.fetchall()]
    assert "assistant_conversations" in tables
    assert "assistant_messages" in tables
    assert "assistant_requests" in tables


@pytest.mark.asyncio
async def test_migration_0009_check_constraints(test_session: AsyncSession) -> None:
    """Verify role and status check constraints on assistant_messages."""
    query = text(
        """
        SELECT conname
        FROM pg_constraint
        WHERE conrelid = 'assistant_messages'::regclass
          AND contype = 'c';
        """
    )
    result = await test_session.execute(query)
    constraints = [row[0] for row in result.fetchall()]
    assert any("role" in c for c in constraints)
    assert any("status" in c for c in constraints)
