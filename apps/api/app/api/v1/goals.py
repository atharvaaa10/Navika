"""REST API router for financial goals, future-value projections, and portfolio/SIP linking."""

import datetime as dt
from typing import Any
from uuid import UUID

import redis.asyncio as redis_async
from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_clock, get_current_user, get_db_session, get_redis_client
from app.core.constants import ANALYTICS_REQUESTS_PER_MIN
from app.core.errors import RateLimitedError
from app.models.user import User
from app.schemas.envelope import SuccessEnvelope
from app.schemas.goals import (
    CreateGoalRequest,
    GoalFlagsSchema,
    GoalInputsSchema,
    GoalProjectionSchema,
    GoalResponse,
    GoalScenarioRequest,
    GoalScenarioResponse,
    LinkedPortfolioSchema,
    LinkedSipSchema,
    PatchGoalRequest,
)
from app.services.goal_service import GoalService
from app.services.rate_limit import check_rate_limit

router = APIRouter(tags=["goals"])


async def _enforce_analytics_rate_limit(
    redis_client: redis_async.Redis,
    user_id: UUID,
    now: dt.datetime,
) -> None:
    """Enforce per-user rate limit covering analytics endpoints."""
    rl_result = await check_rate_limit(
        redis_client,
        prefix="rl_analytics",
        identifier=str(user_id),
        limit=ANALYTICS_REQUESTS_PER_MIN,
        window_seconds=60,
        now_timestamp=int(now.timestamp()),
    )
    if not rl_result.allowed:
        raise RateLimitedError(
            "Analytics rate limit exceeded. Please wait.",
            retry_after=rl_result.retry_after,
        )


def _serialize_goal_response(data: dict[str, Any]) -> GoalResponse:
    return GoalResponse(
        id=str(data["id"]) if data.get("id") else None,
        name=data["name"],
        target_amount=data["target_amount"],
        target_date=data["target_date"],
        months_remaining=data["months_remaining"],
        status=data["status"],
        inputs=GoalInputsSchema(**data["inputs"]),
        projection=GoalProjectionSchema(**data["projection"]),
        linked_portfolios=[
            LinkedPortfolioSchema(
                id=str(p["id"]),
                name=p["name"],
                current_value=str(p["current_value"]),
            )
            for p in data["linked_portfolios"]
        ],
        linked_sips=[
            LinkedSipSchema(
                id=str(s["id"]),
                fund_name=s["fund_name"],
                status=s["status"],
                monthly_amount_used=str(s["monthly_amount_used"]),
            )
            for s in data["linked_sips"]
        ],
        flags=GoalFlagsSchema(**data["flags"]),
        as_of=data["as_of"],
        disclaimer=data["disclaimer"],
        created_at=data.get("created_at"),
    )


@router.get(
    "/goals",
    summary="List all financial goals for current user",
)
async def list_goals(
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[list[GoalResponse]]:
    """Return all goals for current user with live valuations and projections."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = GoalService(session, clock=lambda: clock)
    goals_data = await service.list_goals(current_user.id)
    payload = [_serialize_goal_response(g) for g in goals_data]
    return SuccessEnvelope(data=payload)


@router.post(
    "/goals",
    summary="Create a new financial goal",
    status_code=status.HTTP_201_CREATED,
)
async def create_goal(
    req: CreateGoalRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[GoalResponse]:
    """Create a new financial goal with linked portfolios and SIPs."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = GoalService(session, clock=lambda: clock)
    goal_data = await service.create_goal(
        user_id=current_user.id,
        name=req.name,
        target_amount=req.target_amount,
        target_date=req.target_date,
        manual_current_value=req.manual_current_value,
        manual_monthly_sip=req.manual_monthly_sip,
        portfolio_ids=req.portfolio_ids,
        sip_ids=req.sip_ids,
    )
    return SuccessEnvelope(data=_serialize_goal_response(goal_data))


@router.post(
    "/goals/preview",
    summary="Preview goal projection without saving",
)
async def preview_goal(
    req: CreateGoalRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[GoalResponse]:
    """Compute projection, shortfall, and required SIP for hypothetical goal inputs."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = GoalService(session, clock=lambda: clock)
    preview_data = await service.preview_goal(
        user_id=current_user.id,
        name=req.name,
        target_amount=req.target_amount,
        target_date=req.target_date,
        manual_current_value=req.manual_current_value,
        manual_monthly_sip=req.manual_monthly_sip,
        portfolio_ids=req.portfolio_ids,
        sip_ids=req.sip_ids,
    )
    return SuccessEnvelope(data=_serialize_goal_response(preview_data))


@router.get(
    "/goals/{goal_id}",
    summary="Get single financial goal detail and projection",
)
async def get_goal(
    goal_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[GoalResponse]:
    """Fetch single goal with real-time valuation of linked assets."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = GoalService(session, clock=lambda: clock)
    goal_data = await service.get_goal(goal_id, current_user.id)
    return SuccessEnvelope(data=_serialize_goal_response(goal_data))


@router.post("/goals/{goal_id}/scenarios", summary="Compare what-if scenarios for a saved goal")
async def compare_goal_scenarios(
    goal_id: UUID,
    assumptions: GoalScenarioRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[GoalScenarioResponse]:
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    service = GoalService(session, clock=lambda: clock)
    return SuccessEnvelope(
        data=await service.compare_scenarios(goal_id, current_user.id, assumptions)
    )


@router.patch(
    "/goals/{goal_id}",
    summary="Update financial goal parameters or linked items",
)
@router.put(
    "/goals/{goal_id}",
    summary="Update financial goal parameters or linked items",
)
async def update_goal(
    goal_id: UUID,
    req: PatchGoalRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[GoalResponse]:
    """Update goal targets or replace linked portfolios and SIPs."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = GoalService(session, clock=lambda: clock)
    goal_data = await service.update_goal(
        goal_id=goal_id,
        user_id=current_user.id,
        name=req.name,
        target_amount=req.target_amount,
        target_date=req.target_date,
        manual_current_value=req.manual_current_value,
        manual_monthly_sip=req.manual_monthly_sip,
        portfolio_ids=req.portfolio_ids,
        sip_ids=req.sip_ids,
    )
    return SuccessEnvelope(data=_serialize_goal_response(goal_data))


@router.delete(
    "/goals/{goal_id}",
    summary="Delete financial goal",
)
async def delete_goal(
    goal_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[dict[str, bool]]:
    """Delete goal (linked portfolios and SIPs remain intact)."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = GoalService(session, clock=lambda: clock)
    await service.delete_goal(goal_id, current_user.id)
    return SuccessEnvelope(data={"deleted": True})
