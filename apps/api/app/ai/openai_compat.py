"""OpenAI-compatible streaming chat completions client using httpx.

Provider-neutral: connects to Ollama, Groq, Google Gemini OpenAI endpoint,
OpenRouter, or any local or hosted service implementing POST /chat/completions.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import structlog

from app.ai.llm import (
    LLMClient,
    LLMStreamEvent,
    StopReasonEvent,
    TextDeltaEvent,
    ToolCallEvent,
    UsageEvent,
)
from app.core.errors import AssistantUnavailableError

logger = structlog.get_logger(__name__)


class OpenAICompatClient(LLMClient):
    """Async streaming client for the OpenAI chat completions standard."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_s: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.transport = transport

    def _build_headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def stream_turn(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
    ) -> AsyncIterator[LLMStreamEvent]:
        """Execute a streaming turn over POST /chat/completions with retry and fallback."""
        url = f"{self.base_url}/chat/completions"
        headers = self._build_headers()

        # Build payload
        full_messages = [{"role": "system", "content": system_prompt}] + messages
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": full_messages,
            "stream": True,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream_options": {"include_usage": True},
        }

        if tools:
            payload["tools"] = [{"type": "function", "function": t} for t in tools]
            if tool_choice:
                payload["tool_choice"] = tool_choice

        # Try streaming with retries and stream_options fallback
        async for event in self._stream_with_retries(url, headers, payload):
            yield event

    async def _stream_with_retries(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
    ) -> AsyncIterator[LLMStreamEvent]:
        """Handle network errors, 429 backoff, 5xx retries, and stream_options fallback."""
        max_retries = 2
        supports_stream_options = True

        for attempt in range(max_retries + 1):
            if not supports_stream_options:
                payload.pop("stream_options", None)

            try:
                async with httpx.AsyncClient(
                    transport=self.transport,
                    timeout=httpx.Timeout(self.timeout_s, connect=10.0),
                ) as client:
                    async with client.stream(
                        "POST", url, headers=headers, json=payload
                    ) as response:
                        if response.status_code == 400:
                            err_body = (await response.aread()).decode(errors="replace")
                            # 1. Fallback for stream_options rejection
                            if "stream_options" in err_body and supports_stream_options:
                                logger.info("llm_stream_options_not_supported_retrying")
                                supports_stream_options = False
                                continue
                            # 2. Tools parameter rejection
                            if "tools" in err_body.lower() or "functions" in err_body.lower():
                                raise AssistantUnavailableError(
                                    "The configured AI model does not support tool/function calling."
                                )
                            raise AssistantUnavailableError(
                                "Model request rejected with validation error."
                            )

                        if response.status_code in (429, 500, 502, 503, 504):
                            if attempt < max_retries:
                                retry_after_hdr = response.headers.get("Retry-After")
                                backoff_s = (
                                    min(float(retry_after_hdr), 10.0)
                                    if retry_after_hdr and retry_after_hdr.isdigit()
                                    else float(2**attempt)
                                )
                                logger.warning(
                                    "llm_transient_error_retrying",
                                    status=response.status_code,
                                    attempt=attempt + 1,
                                    backoff_s=backoff_s,
                                )
                                await asyncio.sleep(backoff_s)
                                continue
                            raise AssistantUnavailableError(
                                "AI service is currently busy or experiencing high traffic. Please try again."
                            )

                        if response.status_code != 200:
                            raise AssistantUnavailableError(
                                "AI Assistant service is temporarily unavailable."
                            )

                        # Process streaming response lines
                        async for event in self._parse_sse_stream(response, payload):
                            yield event
                        return

            except (httpx.ConnectError, httpx.ReadTimeout, httpx.NetworkError) as exc:
                if attempt < max_retries:
                    backoff_s = float(2**attempt)
                    logger.warning(
                        "llm_network_error_retrying", attempt=attempt + 1, backoff_s=backoff_s
                    )
                    await asyncio.sleep(backoff_s)
                    continue
                logger.error("llm_network_connection_failed")
                raise AssistantUnavailableError(
                    "Unable to connect to AI Assistant provider."
                ) from exc

    async def _parse_sse_stream(
        self,
        response: httpx.Response,
        request_payload: dict[str, Any],
    ) -> AsyncIterator[LLMStreamEvent]:
        """Assemble SSE lines, tool call argument fragments, and usage."""
        tool_call_fragments: dict[int, dict[str, Any]] = {}
        stop_reason: str | None = None
        usage_received: bool = False
        full_text_accumulator: list[str] = []

        async for line in response.aiter_lines():
            line = line.strip()
            if not line or line.startswith(":"):
                continue  # SSE comment or keep-alive
            if line.startswith("data:"):
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break

                try:
                    chunk = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                # 1. Check for chunk usage (some providers send usage in choices or top-level)
                if "usage" in chunk and chunk["usage"]:
                    u = chunk["usage"]
                    in_tok = u.get("prompt_tokens") or u.get("input_tokens") or 0
                    out_tok = u.get("completion_tokens") or u.get("output_tokens") or 0
                    yield UsageEvent(
                        input_tokens=in_tok, output_tokens=out_tok, usage_estimated=False
                    )
                    usage_received = True

                choices = chunk.get("choices") or []
                if not choices:
                    continue

                choice = choices[0]
                delta = choice.get("delta") or {}

                # 2. Text delta
                text = delta.get("content")
                if text:
                    full_text_accumulator.append(text)
                    yield TextDeltaEvent(text=text)

                # 3. Tool call fragments
                delta_tools = delta.get("tool_calls") or []
                for tc in delta_tools:
                    idx = tc.get("index", 0)
                    if idx not in tool_call_fragments:
                        tool_call_fragments[idx] = {
                            "id": tc.get("id") or f"call_{idx}",
                            "name": tc.get("function", {}).get("name") or "",
                            "arguments": "",
                        }
                    fn = tc.get("function") or {}
                    if fn.get("name") and not tool_call_fragments[idx]["name"]:
                        tool_call_fragments[idx]["name"] = fn["name"]
                    if fn.get("arguments"):
                        tool_call_fragments[idx]["arguments"] += fn["arguments"]

                # 4. Finish reason
                finish = choice.get("finish_reason")
                if finish:
                    stop_reason = finish

        # Yield assembled tool calls
        for idx in sorted(tool_call_fragments.keys()):
            tc_data = tool_call_fragments[idx]
            yield ToolCallEvent(
                id=tc_data["id"],
                name=tc_data["name"],
                args_json=tc_data["arguments"],
                index=idx,
            )

        # Yield fallback estimated usage if provider omitted it
        if not usage_received:
            # Estimate: ~4 characters per token
            prompt_chars = sum(
                len(str(m.get("content") or "")) for m in request_payload.get("messages", [])
            )
            output_chars = sum(len(t) for t in full_text_accumulator) + sum(
                len(tc["arguments"]) for tc in tool_call_fragments.values()
            )
            est_input = max(1, prompt_chars // 4)
            est_output = max(1, output_chars // 4)
            yield UsageEvent(input_tokens=est_input, output_tokens=est_output, usage_estimated=True)

        # Yield final stop reason
        norm_reason = "stop"
        if stop_reason == "tool_calls" or bool(tool_call_fragments):
            norm_reason = "tool_calls"
        elif stop_reason in ("length", "max_tokens"):
            norm_reason = "length"
        elif stop_reason:
            norm_reason = stop_reason

        yield StopReasonEvent(reason=norm_reason)
