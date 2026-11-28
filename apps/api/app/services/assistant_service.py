"""Service layer for AI Assistant business logic, limits, streaming, and goal parsing."""

import json
import logging
import time
from collections.abc import AsyncGenerator
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import redis.asyncio as redis_async
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.assistant_loop import run_assistant_turn
from app.ai.goal_parse import structure_goal_draft
from app.ai.llm import LLMClient, TextDeltaEvent, ToolCallEvent, UsageEvent
from app.ai.prompts import PROMPT_VERSION
from app.ai.tools import default_tool_registry
from app.ai.tools.registry import ToolContext
from app.core.config import Settings, get_settings
from app.core.constants import (
    ASSISTANT_DAILY_TOKEN_BUDGET,
    ASSISTANT_HISTORY_MESSAGES,
    ASSISTANT_MAX_CONVERSATIONS_PER_USER,
    ASSISTANT_MESSAGES_PER_MIN,
    GOAL_PARSE_PER_MIN,
    MAX_MESSAGES_PER_CONVERSATION,
)
from app.core.errors import (
    AssistantBudgetExceededError,
    AssistantBusyError,
    AssistantNotConfiguredError,
    ConversationFullError,
    ConversationLimitReachedError,
    ConversationNotFoundError,
    GoalParseFailedError,
    RateLimitedError,
)
from app.repositories.assistant import AssistantRepository
from app.schemas.assistant import (
    AssistantStatusResponse,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationSummaryResponse,
    DailyUsageItem,
    GoalDraftResponse,
    MessageResponse,
    UsageSummaryResponse,
)
from app.services.rate_limit import check_rate_limit

logger = logging.getLogger(__name__)


class AssistantService:
    """Coordinates conversation management, rate limiting, token budgets, and LLM turns."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        redis_client: redis_async.Redis,
        settings: Settings | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.redis_client = redis_client
        self.settings = settings or get_settings()

    async def get_status(
        self,
        session: AsyncSession,
        user_id: UUID,
        clock: datetime,
    ) -> AssistantStatusResponse:
        """Return assistant configuration status and current daily token budget usage."""
        configured = bool(
            self.settings.llm_provider
            and self.settings.llm_provider.lower() not in ("none", "disabled", "")
        )
        used_tokens = await AssistantRepository.get_daily_token_usage(
            session=session,
            user_id=user_id,
            clock=clock,
        )
        remaining_tokens = max(0, ASSISTANT_DAILY_TOKEN_BUDGET - used_tokens)

        return AssistantStatusResponse(
            configured=configured,
            provider=self.settings.llm_provider,
            model=self.settings.llm_model,
            daily_budget_tokens=ASSISTANT_DAILY_TOKEN_BUDGET,
            daily_used_tokens=used_tokens,
            daily_remaining_tokens=remaining_tokens,
        )

    async def create_conversation(
        self,
        session: AsyncSession,
        user_id: UUID,
        title: str,
    ) -> ConversationSummaryResponse:
        """Create a new assistant conversation after enforcing per-user conversation count limit."""
        current_count = await AssistantRepository.count_conversations(session, user_id)
        if current_count >= ASSISTANT_MAX_CONVERSATIONS_PER_USER:
            raise ConversationLimitReachedError(
                f"Maximum conversations limit ({ASSISTANT_MAX_CONVERSATIONS_PER_USER}) reached."
            )

        conv = await AssistantRepository.create_conversation(session, user_id, title)
        await session.commit()
        return ConversationSummaryResponse.model_validate(conv)

    async def list_conversations(
        self,
        session: AsyncSession,
        user_id: UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> ConversationListResponse:
        """List user conversations with pagination."""
        items, has_more = await AssistantRepository.list_conversations(
            session=session,
            user_id=user_id,
            limit=limit,
            offset=offset,
        )
        return ConversationListResponse(
            items=[ConversationSummaryResponse.model_validate(i) for i in items],
            has_more=has_more,
        )

    async def get_conversation(
        self,
        session: AsyncSession,
        user_id: UUID,
        conversation_id: UUID,
    ) -> ConversationDetailResponse:
        """Get full conversation detail with ordered message history."""
        conv = await AssistantRepository.get_conversation(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
            include_messages=True,
        )
        if not conv:
            raise ConversationNotFoundError("Conversation not found")

        messages = [MessageResponse.model_validate(m) for m in conv.messages]
        return ConversationDetailResponse(
            id=conv.id,
            title=conv.title,
            message_count=conv.message_count,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            messages=messages,
        )

    async def delete_conversation(
        self,
        session: AsyncSession,
        user_id: UUID,
        conversation_id: UUID,
    ) -> bool:
        """Delete single conversation belonging to user."""
        deleted = await AssistantRepository.delete_conversation(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if not deleted:
            raise ConversationNotFoundError("Conversation not found")
        await session.commit()
        return True

    async def delete_all_conversations(
        self,
        session: AsyncSession,
        user_id: UUID,
    ) -> int:
        """Delete all conversations belonging to user."""
        count = await AssistantRepository.delete_all_conversations(session, user_id)
        await session.commit()
        return count

    async def stream_message(
        self,
        user_id: UUID,
        conversation_id: UUID,
        content: str,
        clock: datetime,
        llm_client: LLMClient,
        embedder: Any = None,
    ) -> AsyncGenerator[str, None]:
        """Validate limits, lock conversation, save user message, and stream assistant turn."""
        # 1. Check if assistant is configured
        if not self.settings.llm_provider or self.settings.llm_provider.lower() in (
            "none",
            "disabled",
            "",
        ):
            raise AssistantNotConfiguredError("AI Assistant is not configured.")

        # 2. Rate limit check (10 messages per minute)
        rl_res = await check_rate_limit(
            self.redis_client,
            prefix="rl_assistant_msg",
            identifier=str(user_id),
            limit=ASSISTANT_MESSAGES_PER_MIN,
            window_seconds=60,
            now_timestamp=int(clock.timestamp()),
        )
        if not rl_res.allowed:
            raise RateLimitedError(
                "Assistant message rate limit exceeded. Please wait.",
                retry_after=rl_res.retry_after,
            )

        # 3. Check daily token budget
        async with self.session_factory() as session:
            used_tokens = await AssistantRepository.get_daily_token_usage(session, user_id, clock)
            if used_tokens >= ASSISTANT_DAILY_TOKEN_BUDGET:
                raise AssistantBudgetExceededError("Daily assistant token budget exceeded.")

            # 4. Check conversation existence and ownership
            conv = await AssistantRepository.get_conversation(session, user_id, conversation_id)
            if not conv:
                raise ConversationNotFoundError("Conversation not found")

            # 5. Check conversation message count limit (200 messages)
            if conv.message_count >= MAX_MESSAGES_PER_CONVERSATION:
                raise ConversationFullError(
                    f"Conversation has reached maximum limit of {MAX_MESSAGES_PER_CONVERSATION} messages."
                )

            # 6. Save user message to database
            await AssistantRepository.create_message(
                session=session,
                conversation_id=conversation_id,
                role="user",
                content=content,
                status="complete",
                prompt_version=PROMPT_VERSION,
            )
            await AssistantRepository.increment_message_count(session, conversation_id, delta=1)

            # 7. Fetch recent message history (up to ASSISTANT_HISTORY_MESSAGES)
            recent_msgs = await AssistantRepository.get_recent_messages(
                session=session,
                conversation_id=conversation_id,
                limit=ASSISTANT_HISTORY_MESSAGES,
            )
            await session.commit()

        # Format history excluding the user message we just inserted (since loop appends it)
        history_entries: list[dict[str, Any]] = []
        for m in recent_msgs[:-1]:
            if m.content and m.status == "complete":
                history_entries.append({"role": m.role, "content": m.content})

        # 8. Single-flight concurrency lock per conversation (TTL 60s)
        lock_key = f"assistant:lock:{conversation_id}"
        acquired = await self.redis_client.set(lock_key, "1", nx=True, ex=60)
        if not acquired:
            raise AssistantBusyError(
                "Another request is already in progress for this conversation."
            )

        tool_ctx = ToolContext(
            user_id=user_id,
            session_factory=self.session_factory,
            clock=clock,
            settings=self.settings,
            embedder=embedder,
        )

        try:
            async for sse_chunk in run_assistant_turn(
                llm_client=llm_client,
                tool_registry=default_tool_registry,
                tool_ctx=tool_ctx,
                conversation_id=conversation_id,
                user_message_content=content,
                message_history=history_entries,
                session_factory=self.session_factory,
                user_id=user_id,
                settings=self.settings,
                clock=clock,
            ):
                yield sse_chunk
        finally:
            try:
                await self.redis_client.delete(lock_key)
            except Exception as e:
                logger.warning("Failed to release assistant conversation lock %s: %s", lock_key, e)

    async def get_usage(
        self,
        session: AsyncSession,
        user_id: UUID,
    ) -> UsageSummaryResponse:
        """Retrieve aggregated usage metrics and latency percentiles for the user."""
        summary = await AssistantRepository.get_usage_summary(session, user_id)
        daily_items = [
            DailyUsageItem(
                date=d["date"],
                requests=d["requests"],
                input_tokens=d["input_tokens"],
                output_tokens=d["output_tokens"],
                cost_usd=str(d["cost_usd"]),
            )
            for d in summary.get("by_day", [])
        ]
        return UsageSummaryResponse(
            total_requests=summary["requests"],
            total_input_tokens=summary["input_tokens"],
            total_output_tokens=summary["output_tokens"],
            total_cost_usd=str(summary["est_cost_usd"]),
            p50_latency_ms=summary["p50_latency_ms"],
            p95_latency_ms=summary["p95_latency_ms"],
            p50_ttft_ms=summary["p50_ttft_ms"],
            p95_ttft_ms=summary["p95_ttft_ms"],
            daily_usage=daily_items,
        )

    async def parse_goal(
        self,
        session: AsyncSession,
        user_id: UUID,
        text: str,
        clock: datetime,
        llm_client: LLMClient,
    ) -> GoalDraftResponse:
        """Parse natural-language goal description into structured parameters."""
        if not self.settings.llm_provider or self.settings.llm_provider.lower() in (
            "none",
            "disabled",
            "",
        ):
            raise AssistantNotConfiguredError("AI Assistant is not configured.")

        # Rate limit check (5 requests per minute)
        rl_res = await check_rate_limit(
            self.redis_client,
            prefix="rl_assistant_goal",
            identifier=str(user_id),
            limit=GOAL_PARSE_PER_MIN,
            window_seconds=60,
            now_timestamp=int(clock.timestamp()),
        )
        if not rl_res.allowed:
            raise RateLimitedError(
                "Goal parsing rate limit exceeded. Please wait.",
                retry_after=rl_res.retry_after,
            )

        start_time = time.perf_counter()
        goal_parse_tool = {
            "name": "parse_goal_draft",
            "description": "Extract structured goal parameters from natural language input",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "target": {
                        "type": "object",
                        "properties": {
                            "value": {"type": "number"},
                            "unit": {
                                "type": "string",
                                "enum": ["crore", "lakh", "thousand", "units"],
                            },
                        },
                        "required": ["value", "unit"],
                    },
                    "horizon": {
                        "type": "object",
                        "properties": {
                            "value": {"type": "integer"},
                            "unit": {"type": "string", "enum": ["years", "months"]},
                        },
                        "required": ["value", "unit"],
                    },
                    "category": {
                        "type": "string",
                        "enum": [
                            "retirement",
                            "education",
                            "house",
                            "vehicle",
                            "emergency",
                            "wealth",
                            "vacation",
                            "other",
                        ],
                    },
                    "monthly_sip": {
                        "type": "object",
                        "properties": {
                            "value": {"type": "number"},
                            "unit": {
                                "type": "string",
                                "enum": ["crore", "lakh", "thousand", "units"],
                            },
                        },
                    },
                },
                "required": ["name", "target", "horizon"],
            },
        }

        system_prompt = (
            "You are a financial goal extraction system. Extract structured parameters from user goals. "
            "Call parse_goal_draft with extracted parameters."
        )
        messages = [{"role": "user", "content": text}]

        extracted_args: dict[str, Any] | None = None
        input_tokens = 0
        output_tokens = 0
        usage_estimated = False
        text_response = ""

        try:
            async for event in llm_client.stream_turn(
                system_prompt=system_prompt,
                messages=messages,
                tools=[goal_parse_tool],
                tool_choice={"type": "function", "function": {"name": "parse_goal_draft"}},
                max_tokens=500,
            ):
                if isinstance(event, ToolCallEvent):
                    try:
                        extracted_args = json.loads(event.args_json)
                    except Exception:
                        pass
                elif isinstance(event, TextDeltaEvent):
                    text_response += event.text
                elif isinstance(event, UsageEvent):
                    input_tokens += event.input_tokens
                    output_tokens += event.output_tokens
                    if event.usage_estimated:
                        usage_estimated = True

            # If model replied with plain JSON instead of tool call
            if not extracted_args and text_response:
                try:
                    extracted_args = json.loads(text_response)
                except Exception:
                    pass

            if not extracted_args:
                raise GoalParseFailedError("Could not extract financial goal parameters from text.")

            structured = structure_goal_draft(extracted_args, clock_date=clock.date())

            latency_ms = int((time.perf_counter() - start_time) * 1000)
            cost_usd = (
                Decimal(input_tokens) * self.settings.llm_price_input_per_mtok
                + Decimal(output_tokens) * self.settings.llm_price_output_per_mtok
            ) / Decimal(1_000_000)

            # Audit log request
            await AssistantRepository.create_request(
                session=session,
                user_id=user_id,
                conversation_id=None,
                message_id=None,
                kind="parse_goal",
                model=self.settings.llm_model,
                prompt_version=PROMPT_VERSION,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
                status="ok",
                est_cost_usd=cost_usd,
                usage_estimated=usage_estimated,
            )
            await session.commit()

            # Determine category
            category = str(extracted_args.get("category") or "other").lower()

            return GoalDraftResponse(
                name=structured["name"],
                target_amount=structured["target_amount"],
                target_date=structured["target_date"],
                category=category,
                confidence=0.95,
                suggested_portfolio_ids=[],
                extracted_horizon_months=None,
            )

        except Exception as e:
            latency_ms = int((time.perf_counter() - start_time) * 1000)
            err_code = type(e).__name__
            await AssistantRepository.create_request(
                session=session,
                user_id=user_id,
                conversation_id=None,
                message_id=None,
                kind="parse_goal",
                model=self.settings.llm_model,
                prompt_version=PROMPT_VERSION,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
                status="error",
                error_code=err_code,
                usage_estimated=usage_estimated,
            )
            await session.commit()
            if isinstance(e, (GoalParseFailedError, RateLimitedError)):
                raise
            raise GoalParseFailedError(f"Goal extraction failed: {e}") from e
