"""Shared assistant turn execution helper for selftest and live agent eval suites."""

import json
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.assistant_loop import run_assistant_turn
from app.ai.llm import LLMClient
from app.ai.tools.registry import ToolContext, ToolRegistry
from app.core.config import Settings
from app.evals.schemas import AgentCase
from app.evals.seed import EvalSeedState
from app.evals.validator import resolve_placeholders
from app.models.assistant import AssistantRequest
from app.repositories.assistant import AssistantRepository


def _parse_sse_block(raw_block: str) -> tuple[str | None, dict[str, Any]]:
    event_name: str | None = None
    data_str = ""
    for line in raw_block.splitlines():
        if line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_str = line.split(":", 1)[1].strip()
    if not data_str:
        return event_name, {}
    try:
        parsed = json.loads(data_str)
        return event_name, parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return event_name, {}


async def execute_assistant_case(
    *,
    llm_client: LLMClient,
    tool_registry: ToolRegistry,
    tool_ctx: ToolContext,
    session_factory: async_sessionmaker[AsyncSession],
    user_id: UUID,
    case: AgentCase,
    seed_state: EvalSeedState,
    settings: Settings,
    clock: datetime,
) -> dict[str, Any]:
    """Execute one AgentCase via the real run_assistant_turn loop and collect full telemetry."""
    async with session_factory() as session:
        conv = await AssistantRepository.create_conversation(
            session, user_id=user_id, title=f"eval:{case.id}"
        )
        await AssistantRepository.create_message(
            session,
            conversation_id=conv.id,
            role="user",
            content=str(resolve_placeholders(case.question, seed_state)),
            status="complete",
        )
        await AssistantRepository.increment_message_count(session, conv.id, delta=1)
        await session.commit()
        conv_id = conv.id

    resolved_question = str(resolve_placeholders(case.question, seed_state))
    resolved_history = list(resolve_placeholders(case.history, seed_state))

    text_parts: list[str] = []
    tool_traces: list[dict[str, Any]] = []
    pending_args: dict[str, dict[str, Any]] = {}
    complete_payload: dict[str, Any] = {}
    error_payload: dict[str, Any] | None = None
    assistant_msg_id: str | None = None

    async for raw_sse in run_assistant_turn(
        llm_client=llm_client,
        tool_registry=tool_registry,
        tool_ctx=tool_ctx,
        conversation_id=conv_id,
        user_message_content=resolved_question,
        message_history=resolved_history,
        session_factory=session_factory,
        user_id=user_id,
        settings=settings,
        clock=clock,
    ):
        event_name, payload = _parse_sse_block(raw_sse)
        if event_name == "message_start":
            assistant_msg_id = str(payload.get("message_id") or "")
        elif event_name == "text_delta":
            text_parts.append(str(payload.get("text") or ""))
        elif event_name == "tool_start":
            cid = str(payload.get("tool_call_id") or "")
            raw_a = payload.get("args")
            pending_args[cid] = raw_a if isinstance(raw_a, dict) else {}
        elif event_name == "tool_result":
            cid = str(payload.get("tool_call_id") or "")
            tool_traces.append(
                {
                    "id": cid,
                    "name": payload.get("tool_name"),
                    "args": pending_args.get(cid, {}),
                    "output": payload.get("output") or {},
                    "duration_ms": payload.get("duration_ms", 0),
                    "is_error": bool(payload.get("is_error", False)),
                }
            )
        elif event_name == "error":
            error_payload = payload
        elif event_name == "message_complete":
            complete_payload = payload

    iterations = 0
    tool_calls_count = len(tool_traces)
    async with session_factory() as session:
        if assistant_msg_id:
            req = (
                await session.execute(
                    select(AssistantRequest).where(
                        AssistantRequest.message_id == UUID(assistant_msg_id)
                    )
                )
            ).scalar_one_or_none()
            if req is not None:
                iterations = req.iterations
                tool_calls_count = req.tool_calls

    usage = complete_payload.get("usage") or {}
    in_tok = int(usage.get("input_tokens") or 0)
    out_tok = int(usage.get("output_tokens") or 0)
    latency_ms = int(usage.get("latency_ms") or 0)
    ttft_raw = usage.get("ttft_ms")
    ttft_ms = int(ttft_raw) if ttft_raw is not None else None

    est_cost: float | None = None
    if settings.LLM_PRICE_INPUT_PER_MTOK and settings.LLM_PRICE_OUTPUT_PER_MTOK:
        price_in = Decimal(settings.LLM_PRICE_INPUT_PER_MTOK)
        price_out = Decimal(settings.LLM_PRICE_OUTPUT_PER_MTOK)
        est_dec = (Decimal(in_tok) * price_in + Decimal(out_tok) * price_out) / Decimal(1_000_000)
        est_cost = float(round(est_dec, 8))

    return {
        "answer_text": "".join(text_parts),
        "tool_traces": tool_traces,
        "retrieved_passages": tool_ctx.collected_passages,
        "ungrounded_numbers": complete_payload.get("ungrounded_numbers") or [],
        "citations": complete_payload.get("citations") or [],
        "citation_issues": complete_payload.get("citation_issues") or [],
        "status": complete_payload.get("status") or ("error" if error_payload else "complete"),
        "error": error_payload,
        "latency_ms": latency_ms,
        "ttft_ms": ttft_ms,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "iterations": iterations,
        "tool_calls": tool_calls_count,
        "est_cost_usd": est_cost,
    }
