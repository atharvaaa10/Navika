"""Protocol definition and event types for LLM provider streaming turns."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class TextDeltaEvent:
    """Streamed text token or delta from the model."""

    text: str


@dataclass(frozen=True)
class ToolCallEvent:
    """Model-generated tool call request."""

    id: str
    name: str
    args_json: str
    index: int = 0


@dataclass(frozen=True)
class UsageEvent:
    """Token consumption reported by the model provider or estimated."""

    input_tokens: int
    output_tokens: int
    usage_estimated: bool = False


@dataclass(frozen=True)
class StopReasonEvent:
    """Final turn completion stop reason."""

    reason: str  # "stop", "tool_calls", "length", "other"


# Discriminated union of all streaming events yielded by LLMClient.stream_turn
LLMStreamEvent = TextDeltaEvent | ToolCallEvent | UsageEvent | StopReasonEvent


class LLMClient(Protocol):
    """Protocol for provider-neutral LLM streaming chat completions."""

    def stream_turn(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
    ) -> AsyncIterator[LLMStreamEvent]:
        """Stream an async turn yielding text deltas, tool calls, and usage metrics."""
        ...
