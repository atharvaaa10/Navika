"""Unit tests for OpenAICompatClient with MockTransport."""

import json

import httpx
import pytest

from app.ai.llm import StopReasonEvent, TextDeltaEvent, ToolCallEvent, UsageEvent
from app.ai.openai_compat import OpenAICompatClient
from app.core.errors import AssistantUnavailableError


@pytest.mark.asyncio
async def test_openai_compat_text_streaming() -> None:
    """Verify plain text delta streaming with [DONE] termination."""
    sse_body = (
        'data: {"choices": [{"delta": {"content": "Hello "}, "finish_reason": null}]}\n\n'
        'data: {"choices": [{"delta": {"content": "world!"}, "finish_reason": null}]}\n\n'
        'data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}\n\n'
        "data: [DONE]\n\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer test-key"
        return httpx.Response(
            200, content=sse_body.encode("utf-8"), headers={"content-type": "text/event-stream"}
        )

    transport = httpx.MockTransport(handler)
    provider = OpenAICompatClient(
        base_url="http://mock-llm/v1",
        api_key="test-key",
        model="mock-gpt",
        transport=transport,
    )

    events = []
    async for event in provider.stream_turn(
        system_prompt="You are a helpful assistant",
        messages=[{"role": "user", "content": "Hi"}],
    ):
        events.append(event)

    text_deltas = [e.text for e in events if isinstance(e, TextDeltaEvent)]
    assert "".join(text_deltas) == "Hello world!"
    assert any(isinstance(e, StopReasonEvent) and e.reason == "stop" for e in events)


@pytest.mark.asyncio
async def test_openai_compat_tool_call_fragments() -> None:
    """Verify tool call arguments split across multiple chunk fragments are assembled."""
    sse_body = (
        'data: {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_123", "type": "function", "function": {"name": "get_val", "arguments": "{\\"port"}}]}, "finish_reason": null}]}\n\n'
        'data: {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "folio_id\\": \\"all\\"}"}}]}, "finish_reason": null}]}\n\n'
        'data: {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}\n\n'
        "data: [DONE]\n\n"
    )

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse_body.encode("utf-8"))

    transport = httpx.MockTransport(handler)
    provider = OpenAICompatClient(
        base_url="http://mock-llm/v1",
        api_key="test-key",
        model="mock-gpt",
        transport=transport,
    )

    events = []
    async for event in provider.stream_turn(
        system_prompt="sys",
        messages=[{"role": "user", "content": "val"}],
        tools=[{"name": "get_val", "description": "get val"}],
    ):
        events.append(event)

    tool_calls = [e for e in events if isinstance(e, ToolCallEvent)]
    assert len(tool_calls) == 1
    assert tool_calls[0].name == "get_val"
    assert tool_calls[0].id == "call_123"
    assert json.loads(tool_calls[0].args_json) == {"portfolio_id": "all"}


@pytest.mark.asyncio
async def test_openai_compat_stream_options_usage() -> None:
    """Verify usage reported by provider via stream_options is emitted."""
    sse_body = (
        'data: {"choices": [{"delta": {"content": "Answer"}, "finish_reason": null}]}\n\n'
        'data: {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 150, "completion_tokens": 30}}\n\n'
        "data: [DONE]\n\n"
    )

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse_body.encode("utf-8"))

    transport = httpx.MockTransport(handler)
    provider = OpenAICompatClient(
        base_url="http://mock-llm/v1",
        api_key="test-key",
        model="mock-gpt",
        transport=transport,
    )

    events = []
    async for event in provider.stream_turn(
        system_prompt="sys", messages=[{"role": "user", "content": "hi"}]
    ):
        events.append(event)

    usages = [e for e in events if isinstance(e, UsageEvent)]
    assert len(usages) >= 1
    assert usages[-1].input_tokens == 150
    assert usages[-1].output_tokens == 30
    assert usages[-1].usage_estimated is False


@pytest.mark.asyncio
async def test_openai_compat_retries_on_500() -> None:
    """Verify client retries on transient 500 error."""
    attempts = 0

    def handler(_req: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(500, json={"error": "server error"})
        sse = 'data: {"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}\n\ndata: [DONE]\n\n'
        return httpx.Response(200, content=sse.encode("utf-8"))

    transport = httpx.MockTransport(handler)
    provider = OpenAICompatClient(
        base_url="http://mock-llm/v1",
        api_key="test-key",
        model="mock-gpt",
        transport=transport,
    )

    events = []
    async for event in provider.stream_turn(
        system_prompt="sys", messages=[{"role": "user", "content": "hi"}]
    ):
        events.append(event)

    assert attempts == 2
    assert any(isinstance(e, TextDeltaEvent) and e.text == "ok" for e in events)


@pytest.mark.asyncio
async def test_openai_compat_fails_after_retries_exhausted() -> None:
    """Verify AssistantUnavailableError raised when retries exhausted without dumping secret key."""
    secret_key = "super-secret-sk-12345"

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "service unavailable"})

    transport = httpx.MockTransport(handler)
    provider = OpenAICompatClient(
        base_url="http://mock-llm/v1",
        api_key=secret_key,
        model="mock-gpt",
        transport=transport,
    )

    with pytest.raises(AssistantUnavailableError) as exc_info:
        async for _ in provider.stream_turn(
            system_prompt="sys", messages=[{"role": "user", "content": "hi"}]
        ):
            pass

    # Invariant: Secret key MUST NOT be present in exception string
    assert secret_key not in str(exc_info.value)
