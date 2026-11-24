"""Unit tests for system prompts, versioning, and SSE framing."""

import json

from app.ai.prompts import ASSISTANT_DISCLAIMER, PROMPT_VERSION, SYSTEM_PROMPT, build_system_prompt
from app.ai.sse import format_sse_event, format_sse_heartbeat


def test_system_prompt_version_and_disclaimer() -> None:
    """Verify prompt versioning and educational boundaries."""
    assert PROMPT_VERSION == 1
    assert "Prompt Version: 1" in SYSTEM_PROMPT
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
