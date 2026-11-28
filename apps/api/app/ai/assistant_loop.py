"""Turn execution loop for AI Assistant with streaming SSE, tool execution, and grounding checks."""

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.citations import parse_citations
from app.ai.grounding import find_ungrounded_numbers
from app.ai.llm import LLMClient, StopReasonEvent, TextDeltaEvent, ToolCallEvent, UsageEvent
from app.ai.prompts import PROMPT_VERSION, build_system_prompt
from app.ai.sse import format_sse_event, format_sse_heartbeat
from app.ai.tools.registry import ToolContext, ToolRegistry
from app.core.config import Settings
from app.core.constants import (
    ASSISTANT_MAX_OUTPUT_TOKENS,
    ASSISTANT_MAX_TOOL_ITERATIONS,
)
from app.repositories.assistant import AssistantRepository

logger = logging.getLogger(__name__)

SENTINEL_DONE = object()


def _sanitize_tool_trace_output(tool_name: str, output: dict[str, Any]) -> dict[str, Any]:
    """Strip document passage text from stored tool_trace / request audit metadata."""
    if tool_name != "search_documents":
        return output
    sanitized = dict(output)
    raw_passages = sanitized.get("passages")
    if isinstance(raw_passages, list):
        sanitized["passages"] = [
            {
                "n": p.get("n"),
                "document_id": p.get("document_id"),
                "title": p.get("title"),
                "page": p.get("page"),
                "section": p.get("section"),
                "chunk_type": p.get("chunk_type"),
            }
            for p in raw_passages
            if isinstance(p, dict)
        ]
    return sanitized


async def run_assistant_turn(
    llm_client: LLMClient,
    tool_registry: ToolRegistry,
    tool_ctx: ToolContext,
    conversation_id: UUID,
    user_message_content: str,
    message_history: list[dict[str, Any]],
    session_factory: async_sessionmaker[AsyncSession],
    user_id: UUID,
    settings: Settings,
    clock: datetime,
) -> AsyncGenerator[str, None]:
    """Execute multi-iteration assistant turn yielding SSE-formatted event blocks."""
    start_time = time.perf_counter()
    queue: asyncio.Queue[Any] = asyncio.Queue()

    # Step 1: Create initial assistant message in DB with status='incomplete'
    async with session_factory() as session:
        msg = await AssistantRepository.create_message(
            session=session,
            conversation_id=conversation_id,
            role="assistant",
            content="",
            status="incomplete",
            prompt_version=PROMPT_VERSION,
        )
        await session.commit()
        assistant_msg_id = msg.id

    async def _runner() -> None:
        ttft_ms: int | None = None
        accumulated_text = ""
        all_tool_traces: list[dict[str, Any]] = []
        total_input_tokens = 0
        total_output_tokens = 0
        usage_estimated = False
        iteration = 0
        tool_limit_reached = False

        system_prompt = build_system_prompt(today_iso=clock.strftime("%Y-%m-%d"))

        current_messages: list[dict[str, Any]] = list(message_history)
        current_messages.append({"role": "user", "content": user_message_content})

        try:
            # Emit message_start immediately
            await queue.put(
                format_sse_event(
                    "message_start",
                    {"message_id": str(assistant_msg_id), "role": "assistant"},
                )
            )

            while iteration < ASSISTANT_MAX_TOOL_ITERATIONS:
                iteration += 1
                turn_text = ""
                turn_tool_calls: list[ToolCallEvent] = []
                tools_to_pass = tool_registry.list_schemas()

                async for event in llm_client.stream_turn(
                    system_prompt=system_prompt,
                    messages=current_messages,
                    tools=tools_to_pass,
                    max_tokens=ASSISTANT_MAX_OUTPUT_TOKENS,
                ):
                    if isinstance(event, TextDeltaEvent):
                        if ttft_ms is None:
                            ttft_ms = int((time.perf_counter() - start_time) * 1000)
                        turn_text += event.text
                        accumulated_text += event.text
                        await queue.put(format_sse_event("text_delta", {"text": event.text}))
                    elif isinstance(event, ToolCallEvent):
                        turn_tool_calls.append(event)
                    elif isinstance(event, UsageEvent):
                        total_input_tokens += event.input_tokens
                        total_output_tokens += event.output_tokens
                        if event.usage_estimated:
                            usage_estimated = True
                    elif isinstance(event, StopReasonEvent):
                        pass

                if not turn_tool_calls:
                    # Model provided text answer without tools; turn is complete
                    break

                # Truncate to maximum 5 tool calls per turn if model exceeded
                executed_calls = turn_tool_calls[:5]

                # Check if we hit the iteration ceiling
                if iteration >= ASSISTANT_MAX_TOOL_ITERATIONS:
                    tool_limit_reached = True
                    current_messages.append({"role": "assistant", "content": turn_text})
                    current_messages.append(
                        {
                            "role": "user",
                            "content": (
                                "You have reached the maximum number of tool iterations. "
                                "Please summarize your final answer using only the data gathered so far."
                            ),
                        }
                    )
                    # One final call with tools=None
                    async for event in llm_client.stream_turn(
                        system_prompt=system_prompt,
                        messages=current_messages,
                        tools=None,
                        max_tokens=ASSISTANT_MAX_OUTPUT_TOKENS,
                    ):
                        if isinstance(event, TextDeltaEvent):
                            if ttft_ms is None:
                                ttft_ms = int((time.perf_counter() - start_time) * 1000)
                            accumulated_text += event.text
                            await queue.put(format_sse_event("text_delta", {"text": event.text}))
                        elif isinstance(event, UsageEvent):
                            total_input_tokens += event.input_tokens
                            total_output_tokens += event.output_tokens
                            if event.usage_estimated:
                                usage_estimated = True
                    break

                # Record assistant turn in context
                current_messages.append(
                    {
                        "role": "assistant",
                        "content": turn_text,
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {"name": tc.name, "arguments": tc.args_json},
                            }
                            for tc in executed_calls
                        ],
                    }
                )

                # Execute each tool call
                for tc in executed_calls:
                    try:
                        raw_args = json.loads(tc.args_json) if tc.args_json else {}
                    except Exception:
                        raw_args = {}

                    await queue.put(
                        format_sse_event(
                            "tool_start",
                            {"tool_call_id": tc.id, "tool_name": tc.name, "args": raw_args},
                        )
                    )

                    t0 = time.perf_counter()
                    tool = tool_registry.get(tc.name)
                    if tool is None:
                        output: dict[str, Any] = {
                            "error": {
                                "code": "TOOL_NOT_FOUND",
                                "message": f"Tool '{tc.name}' not found in registry",
                            }
                        }
                    else:
                        output = await tool.execute(raw_args, tool_ctx)
                    dur_ms = int((time.perf_counter() - t0) * 1000)
                    is_err = "error" in output

                    await queue.put(
                        format_sse_event(
                            "tool_result",
                            {
                                "tool_call_id": tc.id,
                                "tool_name": tc.name,
                                "output": (_sanitize_tool_trace_output(tc.name, output)),
                                "duration_ms": dur_ms,
                                "is_error": is_err,
                            },
                        )
                    )

                    all_tool_traces.append(
                        {
                            "id": tc.id,
                            "name": tc.name,
                            "args": raw_args,
                            "output": _sanitize_tool_trace_output(tc.name, output),
                            "duration_ms": dur_ms,
                        }
                    )

                    current_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": tc.name,
                            "content": json.dumps(output),
                        }
                    )

            # Turn execution successfully finished
            collected_passages = tool_ctx.collected_passages
            grounding_inputs: list[Any] = list(all_tool_traces)
            for p in collected_passages:
                if p.get("text"):
                    grounding_inputs.append(str(p["text"]))

            ungrounded = find_ungrounded_numbers(
                text=accumulated_text,
                tool_results=grounding_inputs,
            )
            citations, citation_issues = parse_citations(
                accumulated_text,
                collected_passages,
            )

            latency_ms = int((time.perf_counter() - start_time) * 1000)
            input_price = settings.llm_price_input_per_mtok
            output_price = settings.llm_price_output_per_mtok
            est_cost_usd = (
                Decimal(total_input_tokens) * input_price
                + Decimal(total_output_tokens) * output_price
            ) / Decimal(1_000_000)

            async with session_factory() as session:
                await AssistantRepository.update_message(
                    session=session,
                    message_id=assistant_msg_id,
                    content=accumulated_text,
                    status="complete",
                    tool_trace=all_tool_traces,
                    ungrounded_numbers=ungrounded,
                    citations=citations,
                    citation_issues=citation_issues,
                )
                await AssistantRepository.increment_message_count(
                    session=session,
                    conversation_id=conversation_id,
                    delta=1,
                )
                await AssistantRepository.create_request(
                    session=session,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    message_id=assistant_msg_id,
                    kind="chat",
                    model=settings.llm_model,
                    prompt_version=PROMPT_VERSION,
                    input_tokens=total_input_tokens,
                    output_tokens=total_output_tokens,
                    latency_ms=latency_ms,
                    ttft_ms=ttft_ms,
                    iterations=iteration,
                    tool_calls=len(all_tool_traces),
                    tool_limit_reached=tool_limit_reached,
                    status="ok",
                    est_cost_usd=est_cost_usd,
                    ungrounded_count=len(ungrounded),
                    usage_estimated=usage_estimated,
                )
                await session.commit()

            await queue.put(
                format_sse_event(
                    "message_complete",
                    {
                        "message_id": str(assistant_msg_id),
                        "status": "complete",
                        "finish_reason": "stop",
                        "ungrounded_numbers": ungrounded,
                        "citations": citations,
                        "citation_issues": citation_issues,
                        "usage": {
                            "input_tokens": total_input_tokens,
                            "output_tokens": total_output_tokens,
                            "latency_ms": latency_ms,
                            "ttft_ms": ttft_ms,
                        },
                    },
                )
            )

        except asyncio.CancelledError:
            logger.info("Assistant stream cancelled by client disconnect")

            async def _persist_aborted() -> None:
                async with session_factory() as session:
                    await AssistantRepository.update_message(
                        session=session,
                        message_id=assistant_msg_id,
                        content=accumulated_text,
                        status="incomplete",
                        tool_trace=all_tool_traces,
                    )
                    await AssistantRepository.increment_message_count(
                        session=session,
                        conversation_id=conversation_id,
                        delta=1,
                    )
                    await AssistantRepository.create_request(
                        session=session,
                        user_id=user_id,
                        conversation_id=conversation_id,
                        message_id=assistant_msg_id,
                        kind="chat",
                        model=settings.llm_model,
                        prompt_version=PROMPT_VERSION,
                        input_tokens=total_input_tokens,
                        output_tokens=total_output_tokens,
                        latency_ms=int((time.perf_counter() - start_time) * 1000),
                        status="aborted",
                        error_code="CLIENT_DISCONNECTED",
                        usage_estimated=usage_estimated,
                    )
                    await session.commit()

            await asyncio.shield(_persist_aborted())
            raise

        except Exception as e:
            logger.exception("Assistant stream encountered unexpected error: %s", e)
            err_code = type(e).__name__
            err_msg = str(e) or "An unexpected assistant error occurred"

            async def _persist_error() -> None:
                async with session_factory() as session:
                    await AssistantRepository.update_message(
                        session=session,
                        message_id=assistant_msg_id,
                        content=accumulated_text or err_msg,
                        status="error",
                        tool_trace=all_tool_traces,
                    )
                    await AssistantRepository.increment_message_count(
                        session=session,
                        conversation_id=conversation_id,
                        delta=1,
                    )
                    await AssistantRepository.create_request(
                        session=session,
                        user_id=user_id,
                        conversation_id=conversation_id,
                        message_id=assistant_msg_id,
                        kind="chat",
                        model=settings.llm_model,
                        prompt_version=PROMPT_VERSION,
                        input_tokens=total_input_tokens,
                        output_tokens=total_output_tokens,
                        latency_ms=int((time.perf_counter() - start_time) * 1000),
                        status="error",
                        error_code=err_code,
                        usage_estimated=usage_estimated,
                    )
                    await session.commit()

            try:
                await asyncio.shield(_persist_error())
            except Exception:
                pass

            await queue.put(
                format_sse_event(
                    "error",
                    {"code": err_code, "message": err_msg},
                )
            )
            await queue.put(
                format_sse_event(
                    "message_complete",
                    {
                        "message_id": str(assistant_msg_id),
                        "status": "error",
                        "finish_reason": "error",
                        "ungrounded_numbers": [],
                        "citations": [],
                        "citation_issues": [],
                        "usage": {
                            "input_tokens": total_input_tokens,
                            "output_tokens": total_output_tokens,
                            "latency_ms": int((time.perf_counter() - start_time) * 1000),
                            "ttft_ms": ttft_ms,
                        },
                    },
                )
            )
        finally:
            await queue.put(SENTINEL_DONE)

    runner_task = asyncio.create_task(_runner())

    try:
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=15.0)
                if item is SENTINEL_DONE:
                    break
                yield item
            except TimeoutError:
                yield format_sse_heartbeat()
    finally:
        if not runner_task.done():
            runner_task.cancel()
            try:
                await runner_task
            except asyncio.CancelledError:
                pass
