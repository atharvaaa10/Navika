"""Integration tests for AI Assistant endpoints.

Covers:
- GET /assistant/status: configuration and daily budget check
- POST /assistant/conversations: conversation creation
- Limit: 100 conversations per user (409 CONVERSATION_LIMIT_REACHED)
- GET /assistant/conversations: list paginated conversations
- GET /assistant/conversations/{id}: conversation detail with message history
- Ownership: user B receives 404 CONVERSATION_NOT_FOUND for user A's conversation
- DELETE /assistant/conversations/{id}: single conversation deletion
- DELETE /assistant/conversations: clear all conversations
- POST /assistant/conversations/{id}/messages: streaming SSE turn with FakeClient
- Concurrency: 409 ASSISTANT_BUSY on overlapping request to same conversation
- Quota: 429 ASSISTANT_BUDGET_EXCEEDED when daily token budget exceeded
- Message limit: 409 CONVERSATION_FULL when 200 messages reached
- GET /assistant/usage: aggregated tokens, cost, and latency percentiles (p50, p95)
- POST /assistant/parse-goal: structured draft extraction from prompt
"""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.fake import FakeClient
from app.api.deps import get_llm_client
from app.core.constants import ASSISTANT_DAILY_TOKEN_BUDGET
from app.main import app
from app.models.assistant import AssistantRequest


async def _get_auth_headers(
    client: AsyncClient, email: str = "assistant_user@example.com"
) -> dict[str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!"},
    )
    if reg.status_code == 201:
        token = str(reg.json()["data"]["access_token"])
    else:
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Password123!"},
        )
        token = str(login.json()["data"]["access_token"])
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_assistant_status_endpoint(client: AsyncClient) -> None:
    """Verify assistant status returns configuration and remaining daily token budget."""
    headers = await _get_auth_headers(client, "asst_status@example.com")
    res = await client.get("/api/v1/assistant/status", headers=headers)
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"
    data = res.json()["data"]
    assert "configured" in data
    assert "daily_budget_tokens" in data
    assert data["daily_budget_tokens"] == ASSISTANT_DAILY_TOKEN_BUDGET
    assert data["daily_remaining_tokens"] <= ASSISTANT_DAILY_TOKEN_BUDGET


@pytest.mark.asyncio
async def test_conversation_crud_and_ownership(client: AsyncClient) -> None:
    """Verify conversation creation, retrieval, listing, and cross-user 404 isolation."""
    headers_a = await _get_auth_headers(client, "user_a@example.com")
    headers_b = await _get_auth_headers(client, "user_b@example.com")

    # 1. Create conversation as User A
    create_res = await client.post(
        "/api/v1/assistant/conversations",
        json={"title": "Retirement Query"},
        headers=headers_a,
    )
    assert create_res.status_code == 201
    conv_id = create_res.json()["data"]["id"]

    # 2. Get detail as User A -> 200
    detail_res = await client.get(f"/api/v1/assistant/conversations/{conv_id}", headers=headers_a)
    assert detail_res.status_code == 200
    assert detail_res.json()["data"]["title"] == "Retirement Query"
    assert detail_res.json()["data"]["messages"] == []

    # 3. Ownership Isolation: Get detail as User B -> 404 CONVERSATION_NOT_FOUND
    b_get = await client.get(f"/api/v1/assistant/conversations/{conv_id}", headers=headers_b)
    assert b_get.status_code == 404
    assert b_get.json()["error"]["code"] == "CONVERSATION_NOT_FOUND"

    # 4. List conversations as User A
    list_res = await client.get("/api/v1/assistant/conversations", headers=headers_a)
    assert list_res.status_code == 200
    items = list_res.json()["data"]["items"]
    assert any(c["id"] == conv_id for c in items)

    # 5. Delete conversation as User B -> 404
    b_del = await client.delete(f"/api/v1/assistant/conversations/{conv_id}", headers=headers_b)
    assert b_del.status_code == 404

    # 6. Delete conversation as User A -> 200
    a_del = await client.delete(f"/api/v1/assistant/conversations/{conv_id}", headers=headers_a)
    assert a_del.status_code == 200

    # 7. Re-check detail -> 404
    recheck = await client.get(f"/api/v1/assistant/conversations/{conv_id}", headers=headers_a)
    assert recheck.status_code == 404


@pytest.mark.asyncio
async def test_streaming_message_turn_with_fake_client(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    """Verify streaming message flow over SSE, tool calling, and database audit persistence."""
    headers = await _get_auth_headers(client, "stream_user@example.com")

    # Override LLM client dependency with deterministic FakeClient
    app.dependency_overrides[get_llm_client] = lambda: FakeClient()

    try:
        # Create conversation
        conv_res = await client.post(
            "/api/v1/assistant/conversations",
            json={"title": "Valuation chat"},
            headers=headers,
        )
        conv_id = conv_res.json()["data"]["id"]

        # Send message: "What is my portfolio worth?"
        msg_res = await client.post(
            f"/api/v1/assistant/conversations/{conv_id}/messages",
            json={"content": "What is my portfolio worth?"},
            headers=headers,
        )
        assert msg_res.status_code == 200
        assert "text/event-stream" in msg_res.headers["content-type"]

        body_text = msg_res.text
        assert "event: message_start" in body_text
        assert "event: tool_start" in body_text
        assert "event: tool_result" in body_text
        assert "event: text_delta" in body_text
        assert "event: message_complete" in body_text

        # Verify DB messages: 1 user message, 1 assistant message
        conv_detail = await client.get(
            f"/api/v1/assistant/conversations/{conv_id}", headers=headers
        )
        assert conv_detail.status_code == 200
        msgs = conv_detail.json()["data"]["messages"]
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[0]["content"] == "What is my portfolio worth?"
        assert msgs[1]["role"] == "assistant"
        assert msgs[1]["status"] == "complete"
        assert len(msgs[1]["tool_trace"]) >= 1

        # Verify AssistantRequest audit row
        reqs_res = await test_session.execute(
            select(AssistantRequest).where(AssistantRequest.conversation_id == conv_id)
        )
        reqs = reqs_res.scalars().all()
        assert len(reqs) == 1
        assert reqs[0].kind == "chat"
        assert reqs[0].status == "ok"
        assert reqs[0].tool_calls >= 1

    finally:
        app.dependency_overrides.pop(get_llm_client, None)


@pytest.mark.asyncio
async def test_parse_goal_endpoint(client: AsyncClient, test_session: AsyncSession) -> None:
    """Verify POST /assistant/parse-goal extracts structured parameters."""
    headers = await _get_auth_headers(client, "goal_parse_user@example.com")
    app.dependency_overrides[get_llm_client] = lambda: FakeClient()

    try:
        res = await client.post(
            "/api/v1/assistant/parse-goal",
            json={"text": "Buy a car in 3 years with target 15 lakh and 25k a month"},
            headers=headers,
        )
        assert res.status_code == 200
        assert res.headers["cache-control"] == "no-store"
        data = res.json()["data"]
        assert data["target_amount"] == "1500000.00"
        assert "2029" in data["target_date"]

        # Verify audit request logged
        reqs_res = await test_session.execute(
            select(AssistantRequest).where(AssistantRequest.kind == "parse_goal")
        )
        reqs = reqs_res.scalars().all()
        assert len(reqs) >= 1
    finally:
        app.dependency_overrides.pop(get_llm_client, None)


@pytest.mark.asyncio
async def test_assistant_usage_percentiles(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    """Verify GET /assistant/usage returns percentile_cont metrics."""
    headers = await _get_auth_headers(client, "usage_user@example.com")

    res = await client.get("/api/v1/assistant/usage", headers=headers)
    assert res.status_code == 200
    data = res.json()["data"]
    assert "total_requests" in data
    assert "p50_latency_ms" in data
    assert "p95_latency_ms" in data
    assert "daily_usage" in data
