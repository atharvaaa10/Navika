"""Read-only tool registry and execution context for FolioPilot AI Assistant."""

import json
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.constants import TOOL_RESULT_MAX_CHARS


@dataclass(frozen=True)
class ToolContext:
    """Execution context injected into every tool handler.

    user_id is extracted from the authenticated session and never passed as a model argument.
    """

    user_id: uuid.UUID
    session_factory: async_sessionmaker[AsyncSession]
    clock: datetime
    settings: Settings = field(default_factory=get_settings)
    embedder: Any = None
    _passage_store: list[dict[str, Any]] = field(default_factory=list, repr=False, compare=False)

    def allocate_passage_numbers(self, passages: list[dict[str, Any]]) -> list[int]:
        """Assign strictly increasing request-scoped passage numbers (1, 2, 3...) and record copies."""
        assigned: list[int] = []
        for p in passages:
            n = len(self._passage_store) + 1
            entry = dict(p)
            entry["n"] = n
            self._passage_store.append(entry)
            assigned.append(n)
        return assigned

    @property
    def collected_passages(self) -> list[dict[str, Any]]:
        """Return all passages retrieved during this assistant request."""
        return list(self._passage_store)


ToolHandler = Callable[[Any, ToolContext], Coroutine[Any, Any, dict[str, Any]]]


class Tool:
    """Read-only tool definition exposed to the LLM."""

    def __init__(
        self,
        name: str,
        description: str,
        args_model: type[BaseModel],
        handler: ToolHandler,
    ) -> None:
        self.name = name
        self.description = description
        self.args_model = args_model
        self.handler = handler
        self.read_only: bool = True  # Strict invariant: all Phase 7 tools are read-only

    def get_openai_schema(self) -> dict[str, Any]:
        """Generate OpenAI function definition from Pydantic model with extra='forbid'."""
        schema = self.args_model.model_json_schema()
        # Remove top-level title and extra properties if present
        schema.pop("title", None)
        return {
            "name": self.name,
            "description": self.description,
            "parameters": schema,
        }

    async def execute(
        self,
        raw_args: dict[str, Any],
        ctx: ToolContext,
        *,
        max_result_chars: int = TOOL_RESULT_MAX_CHARS,
    ) -> dict[str, Any]:
        """Validate input arguments and execute handler under safe error handling."""
        try:
            parsed_args = self.args_model.model_validate(raw_args)
        except Exception as e:
            return {
                "error": {
                    "code": "INVALID_TOOL_ARGUMENTS",
                    "message": f"Invalid arguments for tool '{self.name}': {e}",
                }
            }

        try:
            res = await self.handler(parsed_args, ctx)
            return self._truncate_result(res, max_chars=max_result_chars)
        except Exception as e:
            return {
                "error": {
                    "code": "TOOL_EXECUTION_ERROR",
                    "message": f"Error running tool '{self.name}': {e}",
                }
            }

    @staticmethod
    def _truncate_result(
        result: dict[str, Any],
        *,
        max_chars: int = TOOL_RESULT_MAX_CHARS,
    ) -> dict[str, Any]:
        """Ensure tool result stringification does not exceed max_chars."""
        serialized = json.dumps(result)
        if len(serialized) <= max_chars:
            return result

        # Truncate large lists if present
        trunc_marker = "[... TRUNCATED DUE TO SIZE LIMIT ...]"
        result_copy = dict(result)
        for k, v in list(result_copy.items()):
            if isinstance(v, list) and len(v) > 5:
                result_copy[k] = v[:5]
                result_copy["_truncation"] = {
                    "field": k,
                    "original_count": len(v),
                    "retained_count": 5,
                    "marker": trunc_marker,
                }
                break

        res_str = json.dumps(result_copy)
        if len(res_str) > max_chars:
            return {
                "summary": "Result exceeded maximum character limit",
                "marker": trunc_marker,
                "data_preview": res_str[: max(0, max_chars - 200)] + trunc_marker,
            }
        return result_copy


class ToolRegistry:
    """Registry managing available read-only tools."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if not tool.read_only:
            raise ValueError(f"Tool {tool.name} must be read_only=True")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def list_schemas(self) -> list[dict[str, Any]]:
        return [tool.get_openai_schema() for tool in self._tools.values()]

    def all_tools(self) -> list[Tool]:
        return list(self._tools.values())
