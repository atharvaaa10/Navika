"""Server-Sent Events (SSE) framing utilities for streaming AI Assistant responses."""

import json
from typing import Any


def format_sse_event(event_name: str, data: dict[str, Any] | str) -> str:
    """Format SSE event block with event type and single-line JSON data."""
    if isinstance(data, dict):
        payload = json.dumps(data, separators=(",", ":"))
    else:
        payload = json.dumps({"text": data}, separators=(",", ":"))

    return f"event: {event_name}\ndata: {payload}\n\n"


def format_sse_heartbeat() -> str:
    """Format SSE comment line to keep long-running streaming connections alive."""
    return ": heartbeat\n\n"
