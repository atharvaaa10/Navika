"""Assistant database repository queries for conversations, messages, and requests."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.assistant import (
    AssistantConversation,
    AssistantMessage,
    AssistantRequest,
)


class AssistantRepository:
    """Encapsulates all database operations for the AI assistant domain."""

    # --- Conversation Operations ---

    @staticmethod
    async def create_conversation(
        session: AsyncSession,
        user_id: uuid.UUID,
        title: str,
    ) -> AssistantConversation:
        conv = AssistantConversation(
            user_id=user_id,
            title=title[:80],
            message_count=0,
        )
        session.add(conv)
        await session.flush()
        await session.refresh(conv)
        return conv

    @staticmethod
    async def get_conversation(
        session: AsyncSession,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        include_messages: bool = False,
    ) -> AssistantConversation | None:
        query = select(AssistantConversation).where(
            AssistantConversation.id == conversation_id,
            AssistantConversation.user_id == user_id,
        )
        if include_messages:
            query = query.options(selectinload(AssistantConversation.messages))

        result = await session.execute(query)
        return result.scalar_one_or_none()

    @staticmethod
    async def list_conversations(
        session: AsyncSession,
        user_id: uuid.UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[AssistantConversation], bool]:
        query = (
            select(AssistantConversation)
            .where(AssistantConversation.user_id == user_id)
            .order_by(
                AssistantConversation.updated_at.desc(), AssistantConversation.created_at.desc()
            )
            .offset(offset)
            .limit(limit + 1)
        )
        result = await session.execute(query)
        items = list(result.scalars().all())
        has_more = len(items) > limit
        return items[:limit], has_more

    @staticmethod
    async def count_conversations(
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> int:
        query = select(func.count(AssistantConversation.id)).where(
            AssistantConversation.user_id == user_id
        )
        result = await session.execute(query)
        return result.scalar() or 0

    @staticmethod
    async def delete_conversation(
        session: AsyncSession,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> bool:
        query = delete(AssistantConversation).where(
            AssistantConversation.id == conversation_id,
            AssistantConversation.user_id == user_id,
        )
        result = await session.execute(query)
        return int(getattr(result, "rowcount", 0) or 0) > 0

    @staticmethod
    async def delete_all_conversations(
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> int:
        query = delete(AssistantConversation).where(
            AssistantConversation.user_id == user_id,
        )
        result = await session.execute(query)
        return int(getattr(result, "rowcount", 0) or 0)

    @staticmethod
    async def increment_message_count(
        session: AsyncSession,
        conversation_id: uuid.UUID,
        delta: int = 1,
    ) -> None:
        stmt = (
            update(AssistantConversation)
            .where(AssistantConversation.id == conversation_id)
            .values(
                message_count=AssistantConversation.message_count + delta,
                updated_at=func.now(),
            )
        )
        await session.execute(stmt)

    # --- Message Operations ---

    @staticmethod
    async def create_message(
        session: AsyncSession,
        conversation_id: uuid.UUID,
        role: str,
        content: str,
        status: str = "complete",
        tool_trace: list[dict[str, Any]] | None = None,
        ungrounded_numbers: list[dict[str, Any]] | None = None,
        prompt_version: int | None = None,
    ) -> AssistantMessage:
        msg = AssistantMessage(
            conversation_id=conversation_id,
            role=role,
            content=content,
            status=status,
            tool_trace=tool_trace or [],
            ungrounded_numbers=ungrounded_numbers or [],
            prompt_version=prompt_version,
        )
        session.add(msg)
        await session.flush()
        await session.refresh(msg)
        return msg

    @staticmethod
    async def update_message(
        session: AsyncSession,
        message_id: uuid.UUID,
        content: str | None = None,
        status: str | None = None,
        tool_trace: list[dict[str, Any]] | None = None,
        ungrounded_numbers: list[dict[str, Any]] | None = None,
        citations: list[dict[str, Any]] | None = None,
        citation_issues: list[dict[str, Any]] | None = None,
    ) -> AssistantMessage | None:
        values: dict[str, Any] = {}
        if content is not None:
            values["content"] = content
        if status is not None:
            values["status"] = status
        if tool_trace is not None:
            values["tool_trace"] = tool_trace
        if ungrounded_numbers is not None:
            values["ungrounded_numbers"] = ungrounded_numbers
        if citations is not None:
            values["citations"] = citations
        if citation_issues is not None:
            values["citation_issues"] = citation_issues

        if values:
            stmt = (
                update(AssistantMessage)
                .where(AssistantMessage.id == message_id)
                .values(**values)
                .returning(AssistantMessage)
            )
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

        result_msg = await session.get(AssistantMessage, message_id)
        return result_msg

    @staticmethod
    async def get_recent_messages(
        session: AsyncSession,
        conversation_id: uuid.UUID,
        limit: int = 20,
    ) -> list[AssistantMessage]:
        query = (
            select(AssistantMessage)
            .where(AssistantMessage.conversation_id == conversation_id)
            .order_by(AssistantMessage.created_at.desc())
            .limit(limit)
        )
        result = await session.execute(query)
        msgs = list(result.scalars().all())
        msgs.reverse()
        return msgs

    # --- Request & Usage Audit Operations ---

    @staticmethod
    async def create_request(
        session: AsyncSession,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID | None,
        message_id: uuid.UUID | None,
        kind: str,
        model: str,
        prompt_version: int,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: int = 0,
        ttft_ms: int | None = None,
        iterations: int = 1,
        tool_calls: int = 0,
        tool_limit_reached: bool = False,
        status: str = "ok",
        error_code: str | None = None,
        est_cost_usd: Decimal | None = None,
        ungrounded_count: int = 0,
        usage_estimated: bool = False,
    ) -> AssistantRequest:
        req = AssistantRequest(
            user_id=user_id,
            conversation_id=conversation_id,
            message_id=message_id,
            kind=kind,
            model=model,
            prompt_version=prompt_version,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            ttft_ms=ttft_ms,
            iterations=iterations,
            tool_calls=tool_calls,
            tool_limit_reached=tool_limit_reached,
            status=status,
            error_code=error_code,
            est_cost_usd=est_cost_usd,
            ungrounded_count=ungrounded_count,
            usage_estimated=usage_estimated,
        )
        session.add(req)
        await session.flush()
        await session.refresh(req)
        return req

    @staticmethod
    async def get_daily_token_usage(
        session: AsyncSession,
        user_id: uuid.UUID,
        clock: datetime | None = None,
        day_start: datetime | None = None,
        day_end: datetime | None = None,
    ) -> int:
        if clock is not None:
            day_start = clock.replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day_start + timedelta(days=1)
        elif day_start is not None and day_end is None:
            day_start = day_start.replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day_start + timedelta(days=1)
        elif day_start is None:
            now = datetime.now(UTC)
            day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day_start + timedelta(days=1)

        query = select(
            func.coalesce(
                func.sum(AssistantRequest.input_tokens + AssistantRequest.output_tokens), 0
            )
        ).where(
            AssistantRequest.user_id == user_id,
            AssistantRequest.created_at >= day_start,
            AssistantRequest.created_at < day_end,
        )
        result = await session.execute(query)
        return int(result.scalar() or 0)

    @staticmethod
    async def get_usage_summary(
        session: AsyncSession,
        user_id: uuid.UUID,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> dict[str, Any]:
        """Aggregate usage totals, latency percentiles, and daily timeseries."""
        # 1. Overall Aggregates
        base_where = [AssistantRequest.user_id == user_id]
        if start_date is not None:
            base_where.append(AssistantRequest.created_at >= start_date)
        if end_date is not None:
            base_where.append(AssistantRequest.created_at <= end_date)

        p50_latency = func.percentile_cont(0.50).within_group(AssistantRequest.latency_ms)
        p95_latency = func.percentile_cont(0.95).within_group(AssistantRequest.latency_ms)
        p50_ttft = func.percentile_cont(0.50).within_group(AssistantRequest.ttft_ms)
        p95_ttft = func.percentile_cont(0.95).within_group(AssistantRequest.ttft_ms)

        summary_query = select(
            func.count(AssistantRequest.id).label("requests"),
            func.coalesce(func.sum(AssistantRequest.input_tokens), 0).label("input_tokens"),
            func.coalesce(func.sum(AssistantRequest.output_tokens), 0).label("output_tokens"),
            func.sum(AssistantRequest.est_cost_usd).label("est_cost_usd"),
            func.coalesce(func.sum(AssistantRequest.tool_calls), 0).label("tool_calls"),
            func.count(AssistantRequest.id)
            .filter(AssistantRequest.status == "error")
            .label("error_count"),
            func.count(AssistantRequest.id)
            .filter(AssistantRequest.status == "aborted")
            .label("aborted_count"),
            p50_latency.label("p50_latency_ms"),
            p95_latency.label("p95_latency_ms"),
            p50_ttft.label("p50_ttft_ms"),
            p95_ttft.label("p95_ttft_ms"),
            func.bool_or(AssistantRequest.usage_estimated).label("any_usage_estimated"),
        ).where(*base_where)

        res = (await session.execute(summary_query)).one()

        # 2. Breakdown By Day
        day_col = func.date_trunc("day", AssistantRequest.created_at).label("day")
        daily_query = (
            select(
                day_col,
                func.count(AssistantRequest.id).label("requests"),
                func.coalesce(func.sum(AssistantRequest.input_tokens), 0).label("input_tokens"),
                func.coalesce(func.sum(AssistantRequest.output_tokens), 0).label("output_tokens"),
                func.sum(AssistantRequest.est_cost_usd).label("cost_usd"),
            )
            .where(*base_where)
            .group_by(day_col)
            .order_by(day_col.asc())
        )
        daily_res = await session.execute(daily_query)
        by_day = [
            {
                "date": row.day.strftime("%Y-%m-%d")
                if hasattr(row.day, "strftime")
                else str(row.day)[:10],
                "requests": row.requests,
                "input_tokens": row.input_tokens,
                "output_tokens": row.output_tokens,
                "cost_usd": str(row.cost_usd) if row.cost_usd is not None else "0.00",
            }
            for row in daily_res.all()
        ]

        return {
            "requests": res.requests,
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
            "est_cost_usd": str(res.est_cost_usd) if res.est_cost_usd is not None else "0.00",
            "tool_calls": res.tool_calls,
            "error_count": res.error_count,
            "aborted_count": res.aborted_count,
            "p50_latency_ms": float(res.p50_latency_ms) if res.p50_latency_ms is not None else 0.0,
            "p95_latency_ms": float(res.p95_latency_ms) if res.p95_latency_ms is not None else 0.0,
            "p50_ttft_ms": float(res.p50_ttft_ms) if res.p50_ttft_ms is not None else 0.0,
            "p95_ttft_ms": float(res.p95_ttft_ms) if res.p95_ttft_ms is not None else 0.0,
            "usage_estimated": bool(res.any_usage_estimated)
            if res.any_usage_estimated is not None
            else False,
            "by_day": by_day,
        }
