"""REST API routes for AI Assistant conversations, SSE streaming, usage tracking, and goal parsing."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingClient
from app.ai.llm import LLMClient
from app.api.deps import (
    CurrentUser,
    get_assistant_service,
    get_clock,
    get_db_session,
    get_embedding_client,
    get_llm_client,
)
from app.schemas.assistant import (
    AssistantStatusResponse,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationSummaryResponse,
    CreateConversationRequest,
    GoalDraftResponse,
    ParseGoalRequest,
    PostMessageRequest,
    UsageSummaryResponse,
)
from app.schemas.envelope import SuccessEnvelope
from app.services.assistant_service import AssistantService

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get(
    "/status",
    response_model=SuccessEnvelope[AssistantStatusResponse],
    summary="Get AI assistant readiness and token budget status",
)
async def get_assistant_status(
    current_user: CurrentUser,
    response: Response,
    service: Annotated[AssistantService, Depends(get_assistant_service)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[AssistantStatusResponse]:
    """Check whether assistant LLM is configured and retrieve remaining daily token budget."""
    response.headers["Cache-Control"] = "no-store"
    data = await service.get_status(session, current_user.id, clock)
    return SuccessEnvelope(data=data)


@router.post(
    "/conversations",
    response_model=SuccessEnvelope[ConversationSummaryResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Create a new assistant conversation",
)
async def create_conversation(
    payload: CreateConversationRequest,
    current_user: CurrentUser,
    service: Annotated[AssistantService, Depends(get_assistant_service)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SuccessEnvelope[ConversationSummaryResponse]:
    """Start a fresh assistant conversation for the authenticated user."""
    data = await service.create_conversation(session, current_user.id, payload.title)
    return SuccessEnvelope(data=data)


@router.get(
    "/conversations",
    response_model=SuccessEnvelope[ConversationListResponse],
    summary="List assistant conversations",
)
async def list_conversations(
    current_user: CurrentUser,
    response: Response,
    service: Annotated[AssistantService, Depends(get_assistant_service)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SuccessEnvelope[ConversationListResponse]:
    """Retrieve paginated list of conversations belonging to authenticated user."""
    response.headers["Cache-Control"] = "no-store"
    data = await service.list_conversations(session, current_user.id, limit=limit, offset=offset)
    return SuccessEnvelope(data=data)


@router.get(
    "/conversations/{conversation_id}",
    response_model=SuccessEnvelope[ConversationDetailResponse],
    summary="Get conversation detail and message history",
)
async def get_conversation(
    conversation_id: UUID,
    current_user: CurrentUser,
    response: Response,
    service: Annotated[AssistantService, Depends(get_assistant_service)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SuccessEnvelope[ConversationDetailResponse]:
    """Retrieve full conversation details along with all messages."""
    response.headers["Cache-Control"] = "no-store"
    data = await service.get_conversation(session, current_user.id, conversation_id)
    return SuccessEnvelope(data=data)


@router.delete(
    "/conversations/{conversation_id}",
    response_model=SuccessEnvelope[dict[str, bool]],
    summary="Delete a conversation",
)
async def delete_conversation(
    conversation_id: UUID,
    current_user: CurrentUser,
    service: Annotated[AssistantService, Depends(get_assistant_service)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SuccessEnvelope[dict[str, bool]]:
    """Delete a conversation and its messages."""
    await service.delete_conversation(session, current_user.id, conversation_id)
    return SuccessEnvelope(data={"deleted": True})


@router.delete(
    "/conversations",
    response_model=SuccessEnvelope[dict[str, int]],
    summary="Delete all conversations",
)
async def delete_all_conversations(
    current_user: CurrentUser,
    service: Annotated[AssistantService, Depends(get_assistant_service)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SuccessEnvelope[dict[str, int]]:
    """Delete all conversations belonging to the authenticated user."""
    count = await service.delete_all_conversations(session, current_user.id)
    return SuccessEnvelope(data={"deleted_count": count})


@router.post(
    "/conversations/{conversation_id}/messages",
    summary="Send a message and stream assistant response via SSE",
)
async def post_message(
    conversation_id: UUID,
    payload: PostMessageRequest,
    current_user: CurrentUser,
    service: Annotated[AssistantService, Depends(get_assistant_service)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
    embedder: Annotated[EmbeddingClient | None, Depends(get_embedding_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> StreamingResponse:
    """Send user message to conversation and stream assistant turn as Server-Sent Events."""
    stream_generator = service.stream_message(
        user_id=current_user.id,
        conversation_id=conversation_id,
        content=payload.content,
        clock=clock,
        llm_client=llm_client,
        embedder=embedder,
    )

    return StreamingResponse(
        stream_generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store, no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/usage",
    response_model=SuccessEnvelope[UsageSummaryResponse],
    summary="Get user AI assistant usage summary and latency percentiles",
)
async def get_usage(
    current_user: CurrentUser,
    response: Response,
    service: Annotated[AssistantService, Depends(get_assistant_service)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SuccessEnvelope[UsageSummaryResponse]:
    """Retrieve aggregated token usage, cost, and latency percentiles (p50, p95)."""
    response.headers["Cache-Control"] = "no-store"
    data = await service.get_usage(session, current_user.id)
    return SuccessEnvelope(data=data)


@router.post(
    "/parse-goal",
    response_model=SuccessEnvelope[GoalDraftResponse],
    summary="Parse natural-language goal description into structured parameters",
)
async def parse_goal(
    payload: ParseGoalRequest,
    current_user: CurrentUser,
    response: Response,
    service: Annotated[AssistantService, Depends(get_assistant_service)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[GoalDraftResponse]:
    """Extract structured financial goal draft (name, target, horizon) from user prompt."""
    response.headers["Cache-Control"] = "no-store"
    data = await service.parse_goal(
        session=session,
        user_id=current_user.id,
        text=payload.text,
        clock=clock,
        llm_client=llm_client,
    )
    return SuccessEnvelope(data=data)
