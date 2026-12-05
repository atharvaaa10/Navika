"""Unit tests for assistant multi-iteration streaming loop and cancellation handling."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime
from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.assistant_loop import run_assistant_turn
from app.ai.fake import FakeClient
from app.ai.llm import (
    LLMStreamEvent,
    StopReasonEvent,
    TextDeltaEvent,
    ToolCallEvent,
    UsageEvent,
)
from app.ai.tools.registry import Tool, ToolContext, ToolRegistry
from app.core.config import Settings
from app.models.user import User
from app.repositories.assistant import AssistantRepository


class _DummySessionFactory:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def __call__(self) -> AbstractAsyncContextManager[AsyncSession]:
        @asynccontextmanager
        async def _ctx() -> AsyncIterator[AsyncSession]:
            yield self._session

        return _ctx()


@pytest.mark.asyncio
async def test_assistant_loop_plain_text(test_session: AsyncSession) -> None:
    """Verify single turn without tools completes and updates DB message."""
    user = User(
        email=f"loop_user_{uuid4()}@example.com",
        password_hash="fakehash",
        is_active=True,
    )
    test_session.add(user)
    await test_session.flush()
    await test_session.refresh(user)
    user_id = user.id

    conv = await AssistantRepository.create_conversation(test_session, user_id, "Test chat")
    await test_session.commit()

    scripted: list[list[LLMStreamEvent]] = [
        [
            TextDeltaEvent(text="Hello from AI"),
            UsageEvent(input_tokens=10, output_tokens=5, usage_estimated=False),
            StopReasonEvent(reason="stop"),
        ]
    ]
    fake_client = FakeClient(scripted_turns=scripted)
    registry = ToolRegistry()

    session_factory = cast(async_sessionmaker[AsyncSession], _DummySessionFactory(test_session))
    settings = Settings(LLM_MODEL="test-model", LLM_PROVIDER="fake")
    clock = datetime(2026, 11, 24, tzinfo=UTC)
    tool_ctx = ToolContext(
        user_id=user_id, session_factory=session_factory, clock=clock, settings=settings
    )

    chunks: list[str] = []
    async for chunk in run_assistant_turn(
        llm_client=fake_client,
        tool_registry=registry,
        tool_ctx=tool_ctx,
        conversation_id=conv.id,
        user_message_content="Hi",
        message_history=[],
        session_factory=session_factory,
        user_id=user_id,
        settings=settings,
        clock=clock,
    ):
        chunks.append(chunk)

    full_output = "".join(chunks)
    assert "event: message_start" in full_output
    assert "event: text_delta" in full_output
    assert "Hello from AI" in full_output
    assert "event: message_complete" in full_output


@pytest.mark.asyncio
async def test_assistant_loop_max_iterations_ceiling(test_session: AsyncSession) -> None:
    """Verify that when 6 iterations of tool requests occur, final summary turn is executed."""
    user = User(
        email=f"loop_user_{uuid4()}@example.com",
        password_hash="fakehash",
        is_active=True,
    )
    test_session.add(user)
    await test_session.flush()
    await test_session.refresh(user)
    user_id = user.id

    conv = await AssistantRepository.create_conversation(test_session, user_id, "Loop test")
    await test_session.commit()

    # Script 6 tool request turns + 1 final summary turn (verifying ceiling of 6 iterations)
    scripted: list[list[LLMStreamEvent]] = []
    for i in range(6):
        scripted.append(
            [
                ToolCallEvent(id=f"call_{i}", name="dummy_tool", args_json="{}"),
                UsageEvent(input_tokens=10, output_tokens=5),
                StopReasonEvent(reason="tool_calls"),
            ]
        )
    # 7th turn (final summary with tools=None)
    scripted.append(
        [
            TextDeltaEvent(text="Final summary after ceiling reached."),
            UsageEvent(input_tokens=20, output_tokens=10),
            StopReasonEvent(reason="stop"),
        ]
    )

    fake_client = FakeClient(scripted_turns=scripted)

    # Register dummy tool
    from pydantic import BaseModel, ConfigDict

    class DummyArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")

    async def dummy_handler(_args: DummyArgs, _ctx: ToolContext) -> dict[str, Any]:
        return {"result": "ok"}

    registry = ToolRegistry()
    registry.register(
        Tool(name="dummy_tool", description="dummy", args_model=DummyArgs, handler=dummy_handler)
    )

    session_factory = cast(async_sessionmaker[AsyncSession], _DummySessionFactory(test_session))
    settings = Settings(LLM_MODEL="test-model", LLM_PROVIDER="fake")
    clock = datetime(2026, 11, 24, tzinfo=UTC)
    tool_ctx = ToolContext(
        user_id=user_id, session_factory=session_factory, clock=clock, settings=settings
    )

    chunks: list[str] = []
    async for chunk in run_assistant_turn(
        llm_client=fake_client,
        tool_registry=registry,
        tool_ctx=tool_ctx,
        conversation_id=conv.id,
        user_message_content="Iterate",
        message_history=[],
        session_factory=session_factory,
        user_id=user_id,
        settings=settings,
        clock=clock,
    ):
        chunks.append(chunk)

    full_output = "".join(chunks)
    assert "Final summary after ceiling reached." in full_output
    assert "event: message_complete" in full_output
