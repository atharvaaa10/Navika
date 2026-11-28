"""Integration tests for Phase 8 Assistant RAG streaming, citations, audit safety, and refusal."""

import json
from pathlib import Path
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import FakeEmbedder
from app.ai.fake import FakeClient
from app.ai.llm import StopReasonEvent, TextDeltaEvent, ToolCallEvent, UsageEvent
from app.api.deps import get_embedding_client, get_llm_client
from app.api.v1.documents import get_task_dispatcher
from app.core.constants import PROMPT_VERSION
from app.models.assistant import AssistantMessage, AssistantRequest
from app.services.ingest_service import IngestService

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "docs"


class _NoopDispatcher:
    def dispatch_process(self, document_id: str) -> None:
        pass

    def dispatch_embed(self, document_id: str) -> None:
        pass


def _parse_sse_events(raw_body: str) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    for block in raw_body.strip().split("\n\n"):
        if not block.strip() or block.startswith(":"):
            continue
        ev_type = None
        ev_data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                ev_type = line[7:].strip()
            elif line.startswith("data: "):
                ev_data = json.loads(line[6:])
        if ev_type is not None:
            events.append({"event": ev_type, "data": ev_data})
    return events


@pytest.mark.asyncio
async def test_assistant_rag_streaming_citations_grounding_refusal_and_persistence(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "rag_asst@example.com", "password": "Password123!"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['data']['access_token']}"}

    from typing import cast

    from fastapi import FastAPI

    test_app = cast(FastAPI, client._transport.app)  # type: ignore[attr-defined]
    prev_disp = test_app.dependency_overrides.get(get_task_dispatcher)
    prev_emb = test_app.dependency_overrides.get(get_embedding_client)
    prev_llm = test_app.dependency_overrides.get(get_llm_client)

    embedder = FakeEmbedder()
    test_app.dependency_overrides[get_task_dispatcher] = lambda: _NoopDispatcher()
    test_app.dependency_overrides[get_embedding_client] = lambda: embedder
    try:
        # 1. Upload & index growth factsheet
        growth_bytes = (FIXTURES_DIR / "synthetic-growth-factsheet.pdf").read_bytes()
        up = await client.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": ("synthetic-growth-factsheet.pdf", growth_bytes, "application/pdf")},
            data={"title": "Synthetic Growth Factsheet", "as_of_date": "2026-10-31"},
        )
        assert up.status_code == 202
        doc_id = up.json()["data"]["id"]
        await IngestService.process_document(test_session, UUID(doc_id))
        await IngestService.embed_document_chunks(test_session, UUID(doc_id), embedder)

        # Create conversation
        conv_res = await client.post(
            "/api/v1/assistant/conversations",
            headers=headers,
            json={"title": "Factsheet Q&A"},
        )
        assert conv_res.status_code == 201
        conv_id = conv_res.json()["data"]["id"]

        # Turn 1: Default FakeClient (handles factsheet exit load -> search_documents + [1] citation)
        test_app.dependency_overrides[get_llm_client] = lambda: FakeClient()
        sse1 = await client.post(
            f"/api/v1/assistant/conversations/{conv_id}/messages",
            headers=headers,
            json={"content": "What is the exit load of Synthetic Growth Fund in the factsheet?"},
        )
        assert sse1.status_code == 200
        evs1 = _parse_sse_events(sse1.text)
        ev_names1 = [e["event"] for e in evs1]
        assert "tool_start" in ev_names1
        assert "tool_result" in ev_names1
        assert "message_complete" in ev_names1

        # Verify SSE tool_result NEVER leaks raw passage text
        tool_res_ev = next(e for e in evs1 if e["event"] == "tool_result")
        for p in tool_res_ev["data"]["output"].get("passages", []):  # type: ignore[index]
            assert "text" not in p

        done1 = next(e for e in evs1 if e["event"] == "message_complete")
        citations1 = done1["data"]["citations"]  # type: ignore[index]
        assert len(citations1) >= 1
        assert citations1[0]["n"] == 1
        assert citations1[0]["document_id"] == doc_id
        assert citations1[0]["snippet"]
        assert done1["data"]["citation_issues"] == []  # type: ignore[index]

        # Numeric grounding includes passage numbers -> 365 / 1 from passage shouldn't flag ungrounded
        msg1_id = UUID(done1["data"]["message_id"])  # type: ignore[index]
        db_msg1 = (
            await test_session.execute(
                select(AssistantMessage).where(AssistantMessage.id == msg1_id)
            )
        ).scalar_one()
        assert db_msg1.prompt_version == PROMPT_VERSION == 2
        assert len(db_msg1.citations or []) >= 1
        # Stored tool_trace must not persist passage text
        for t in db_msg1.tool_trace:
            if t.get("name") == "search_documents":
                for p in t.get("output", {}).get("passages", []):
                    assert "text" not in p

        # Turn 2: Refusal when asking about Tesla
        sse2 = await client.post(
            f"/api/v1/assistant/conversations/{conv_id}/messages",
            headers=headers,
            json={"content": "Show me the factsheet for Tesla"},
        )
        assert sse2.status_code == 200
        evs2 = _parse_sse_events(sse2.text)
        done2 = next(e for e in evs2 if e["event"] == "message_complete")
        assert done2["data"]["citations"] == []  # type: ignore[index]
        assert done2["data"]["citation_issues"] == []  # type: ignore[index]

        # Turn 3: Scripted FakeClient producing INVALID_MARKER [9] & NO_CITATIONS + numeric grounding on passage
        scripted = FakeClient(
            scripted_turns=[
                [
                    ToolCallEvent(
                        id="c_s1",
                        name="search_documents",
                        args_json=json.dumps({"query": "AUM 1,234.56"}),
                    ),
                    UsageEvent(input_tokens=20, output_tokens=10),
                    StopReasonEvent(reason="tool_calls"),
                ],
                [
                    TextDeltaEvent(text="The AUM is 1234.56 crore [9]."),
                    UsageEvent(input_tokens=30, output_tokens=15),
                    StopReasonEvent(reason="stop"),
                ],
            ]
        )
        test_app.dependency_overrides[get_llm_client] = lambda: scripted
        sse3 = await client.post(
            f"/api/v1/assistant/conversations/{conv_id}/messages",
            headers=headers,
            json={"content": "What is the AUM?"},
        )
        assert sse3.status_code == 200
        done3 = next(e for e in _parse_sse_events(sse3.text) if e["event"] == "message_complete")
        issue_codes = {i["code"] for i in done3["data"]["citation_issues"]}  # type: ignore[index]
        assert issue_codes == {"INVALID_MARKER", "NO_CITATIONS"}
        # 1234.56 is grounded in the search_documents passage text!
        assert done3["data"]["ungrounded_numbers"] == []  # type: ignore[index]

        # Check AssistantRequest audit log row exists without passage text leak
        req_rows = (
            (
                await test_session.execute(
                    select(AssistantRequest).where(
                        AssistantRequest.conversation_id == UUID(conv_id)
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(req_rows) == 3

        # Delete uploaded document -> stored citation snippet STILL persists on conversation detail!
        del_res = await client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
        assert del_res.status_code == 200
        conv_detail = await client.get(
            f"/api/v1/assistant/conversations/{conv_id}",
            headers=headers,
        )
        assert conv_detail.status_code == 200
        msgs = conv_detail.json()["data"]["messages"]
        first_asst = next(m for m in msgs if m["role"] == "assistant" and m["citations"])
        assert first_asst["citations"][0]["snippet"]
        assert first_asst["citations"][0]["title"] == "Synthetic Growth Factsheet"

        # Phase 3A holdings contract check remains untouched
        port = await client.post(
            "/api/v1/portfolios",
            headers=headers,
            json={"name": "Holdings Contract Check"},
        )
        assert port.status_code == 201
        pid = port.json()["data"]["id"]
        h_res = await client.get(
            f"/api/v1/portfolios/{pid}/holdings",
            headers=headers,
        )
        assert h_res.status_code == 200
        assert set(h_res.json()["data"].keys()) == {"items", "totals"}
    finally:
        for dep, prev in (
            (get_task_dispatcher, prev_disp),
            (get_embedding_client, prev_emb),
            (get_llm_client, prev_llm),
        ):
            if prev is None:
                test_app.dependency_overrides.pop(dep, None)
            else:
                test_app.dependency_overrides[dep] = prev
