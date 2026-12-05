"""Unit tests for system prompts, versioning, and SSE framing."""

import json

from app.ai.fake import FakeClient
from app.ai.llm import TextDeltaEvent
from app.ai.prompts import ASSISTANT_DISCLAIMER, PROMPT_VERSION, SYSTEM_PROMPT, build_system_prompt
from app.ai.sse import format_sse_event, format_sse_heartbeat


def test_fake_client_prefers_query_matched_passage() -> None:
    """FakeClient selects the passage matching query terms rather than blindly picking index 0."""
    import asyncio

    client = FakeClient()
    messages = [
        {"role": "user", "content": "What is the expense ratio of Synthetic Growth Fund?"},
        {
            "role": "tool",
            "name": "search_documents",
            "content": json.dumps(
                {
                    "passages": [
                        {
                            "n": 1,
                            "document_title": "Synthetic Debt Factsheet",
                            "section": "Summary",
                            "text": "Exit load is 0.50% within 90 days.",
                        },
                        {
                            "n": 2,
                            "document_title": "Synthetic Growth Factsheet",
                            "section": "Fees",
                            "text": "Direct Plan Total Expense Ratio is 0.45% per annum.",
                        },
                    ]
                }
            ),
        },
    ]

    async def _collect() -> str:
        out: list[str] = []
        async for ev in client.stream_turn(system_prompt="test", messages=messages):
            if isinstance(ev, TextDeltaEvent):
                out.append(ev.text)
        return "".join(out)

    reply = asyncio.run(_collect())
    assert "0.45%" in reply
    assert "[2]" in reply


def test_system_prompt_version_and_disclaimer() -> None:
    """Verify prompt versioning and educational boundaries."""
    assert PROMPT_VERSION == 2
    assert "Prompt Version: 2" in SYSTEM_PROMPT
    assert "You do NOT provide financial, tax, or legal advice" in SYSTEM_PROMPT
    assert len(ASSISTANT_DISCLAIMER) > 20

    dynamic_prompt = build_system_prompt("2026-11-24")
    assert "Today's Date: 2026-11-24" in dynamic_prompt


def test_format_sse_event_and_heartbeat() -> None:
    """Verify SSE line framing rules."""
    ev = format_sse_event("text_delta", {"text": "Hello"})
    assert ev.startswith("event: text_delta\n")
    assert ev.endswith("\n\n")

    lines = ev.strip().split("\n")
    assert lines[0] == "event: text_delta"
    assert lines[1].startswith("data: ")
    data_payload = json.loads(lines[1][6:])
    assert data_payload == {"text": "Hello"}

    hb = format_sse_heartbeat()
    assert hb == ": heartbeat\n\n"
