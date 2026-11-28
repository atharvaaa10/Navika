"""Pydantic schemas for the AI assistant domain."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import ASSISTANT_MAX_MESSAGE_CHARS


class CreateConversationRequest(BaseModel):
    """Payload to initiate a new assistant conversation."""

    title: str = Field(default="New conversation", min_length=1, max_length=80)


class PostMessageRequest(BaseModel):
    """Payload to send a user message to a conversation."""

    content: str = Field(min_length=1, max_length=ASSISTANT_MAX_MESSAGE_CHARS)


class ParseGoalRequest(BaseModel):
    """Payload to extract structured goal parameters from natural language."""

    text: str = Field(min_length=3, max_length=500)


class ConversationSummaryResponse(BaseModel):
    """Summary representation of an assistant conversation for list views."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime | None = None


class ConversationListResponse(BaseModel):
    """Paginated collection of conversations."""

    items: list[ConversationSummaryResponse]
    has_more: bool


class MessageResponse(BaseModel):
    """Single message in an assistant conversation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    role: str
    content: str
    status: str
    tool_trace: list[dict[str, Any]] = Field(default_factory=list)
    ungrounded_numbers: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    citation_issues: list[dict[str, Any]] = Field(default_factory=list)
    prompt_version: int | None = None
    created_at: datetime

    @field_validator(
        "tool_trace", "ungrounded_numbers", "citations", "citation_issues", mode="before"
    )
    @classmethod
    def _none_list_to_empty(cls, value: Any) -> Any:
        return [] if value is None else value


class ConversationDetailResponse(BaseModel):
    """Full conversation detail with conversation history messages."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime | None = None
    messages: list[MessageResponse] = Field(default_factory=list)


class AssistantStatusResponse(BaseModel):
    """Assistant availability, provider, and user daily budget status."""

    configured: bool
    provider: str
    model: str
    daily_budget_tokens: int
    daily_used_tokens: int
    daily_remaining_tokens: int


class DailyUsageItem(BaseModel):
    """Daily token and cost aggregation item."""

    date: str
    requests: int
    input_tokens: int
    output_tokens: int
    cost_usd: str


class UsageSummaryResponse(BaseModel):
    """Aggregated usage metrics for the current user."""

    total_requests: int
    total_input_tokens: int
    total_output_tokens: int
    total_cost_usd: str
    p50_latency_ms: float
    p95_latency_ms: float
    p50_ttft_ms: float
    p95_ttft_ms: float
    daily_usage: list[DailyUsageItem] = Field(default_factory=list)


class GoalDraftResponse(BaseModel):
    """Structured financial goal draft extracted from user prompt."""

    name: str
    target_amount: str
    target_date: str
    category: str
    confidence: float
    suggested_portfolio_ids: list[str] = Field(default_factory=list)
    extracted_horizon_months: int | None = None
