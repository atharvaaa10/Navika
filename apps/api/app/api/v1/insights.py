"""REST API router for Phase 10 Insights (SIP health, benchmark, cost drag, goal probability)."""

import datetime as dt
from decimal import Decimal
from uuid import UUID

import redis.asyncio as redis_async
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_clock, get_current_user, get_db_session, get_redis_client
from app.api.v1.rebalance import _enforce_analytics_rate_limit
from app.core.constants import (
    COST_DRAG_DEFAULT_RETURN_PCT,
    COST_DRAG_DEFAULT_YEARS,
    GOAL_ANNUAL_RETURN_PCT,
)
from app.models.user import User
from app.schemas.envelope import SuccessEnvelope
from app.schemas.fund_overlap import FundOverlapResponse
from app.schemas.insights import (
    BenchmarkComparisonResponse,
    DeleteFundCostResponse,
    FundCostItemSchema,
    FundCostListResponse,
    GoalProbabilityPreviewRequest,
    GoalProbabilityRequest,
    GoalProbabilityResponse,
    PortfolioCostDragResponse,
    SipHealthResponse,
    UpsertFundCostRequest,
)
from app.services.fund_overlap_service import get_fund_overlap
from app.services.insights_service import InsightsService

router = APIRouter(tags=["insights"])


@router.get("/portfolios/{portfolio_id}/fund-overlap", summary="Compare disclosed fund holdings")
async def get_portfolio_fund_overlap(
    portfolio_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[FundOverlapResponse]:
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"
    return SuccessEnvelope(
        data=await get_fund_overlap(session, portfolio_id, current_user.id, clock)
    )


@router.get(
    "/portfolios/{portfolio_id}/sip-health",
    summary="Evaluate per-SIP adherence, streaks, health labels, and stop-contributing what-if",
)
async def get_portfolio_sip_health(
    portfolio_id: UUID,
    response: Response,
    stop_after_months: int | None = Query(default=None),
    horizon_months: int = Query(default=12),
    annual_return_pct: Decimal = Query(default=GOAL_ANNUAL_RETURN_PCT),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[SipHealthResponse]:
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    data = await InsightsService.get_sip_health(
        session,
        portfolio_id,
        current_user.id,
        clock,
        stop_after_months=stop_after_months,
        horizon_months=horizon_months,
        annual_return_pct=annual_return_pct,
    )
    return SuccessEnvelope(data=data)


@router.get(
    "/portfolios/{portfolio_id}/benchmark",
    summary="Compare portfolio cash flows against a tracked benchmark fund",
)
async def get_portfolio_benchmark(
    portfolio_id: UUID,
    response: Response,
    scheme_code: int = Query(..., description="AMFI scheme code of the benchmark fund"),
    scheme_code_must_be_active: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[BenchmarkComparisonResponse]:
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    data = await InsightsService.get_benchmark_comparison(
        session,
        portfolio_id,
        current_user.id,
        scheme_code,
        clock,
        scheme_code_must_be_active=scheme_code_must_be_active,
    )
    return SuccessEnvelope(data=data)


@router.put(
    "/fund-costs/{scheme_code}",
    summary="Save or update user-entered expense ratio (%) for a fund",
)
async def upsert_fund_cost(
    scheme_code: int,
    payload: UpsertFundCostRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[FundCostItemSchema]:
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    data = await InsightsService.upsert_fund_cost(
        session,
        user_id=current_user.id,
        scheme_code=scheme_code,
        expense_ratio_pct=payload.expense_ratio_pct,
    )
    return SuccessEnvelope(data=data)


@router.get(
    "/fund-costs",
    summary="List all user-entered fund expense ratios",
)
async def list_fund_costs(
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[FundCostListResponse]:
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    data = await InsightsService.list_fund_costs(session, user_id=current_user.id)
    return SuccessEnvelope(data=data)


@router.delete(
    "/fund-costs/{scheme_code}",
    summary="Clear user-entered expense ratio for a fund",
)
async def delete_fund_cost(
    scheme_code: int,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[DeleteFundCostResponse]:
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    data = await InsightsService.delete_fund_cost(
        session,
        user_id=current_user.id,
        scheme_code=scheme_code,
    )
    return SuccessEnvelope(data=data)


@router.get(
    "/portfolios/{portfolio_id}/cost-drag",
    summary="Compute portfolio annual expense cost and compounding cost drag from user-entered TERs",
)
async def get_portfolio_cost_drag(
    portfolio_id: UUID,
    response: Response,
    years: int = Query(default=COST_DRAG_DEFAULT_YEARS),
    gross_return_pct: Decimal = Query(default=COST_DRAG_DEFAULT_RETURN_PCT),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[PortfolioCostDragResponse]:
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    data = await InsightsService.get_portfolio_cost_drag(
        session,
        portfolio_id,
        current_user.id,
        clock,
        years=years,
        gross_return_pct=gross_return_pct,
    )
    return SuccessEnvelope(data=data)


@router.post(
    "/goals/{goal_id}/probability",
    summary="Simulate Monte Carlo probability of reaching a saved goal",
)
async def post_goal_probability(
    goal_id: UUID,
    payload: GoalProbabilityRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[GoalProbabilityResponse]:
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    data = await InsightsService.get_goal_probability(
        session,
        goal_id,
        current_user.id,
        clock,
        payload,
    )
    return SuccessEnvelope(data=data)


@router.post(
    "/goals/probability-preview",
    summary="Preview Monte Carlo goal probability without persisting goal changes",
)
async def post_goal_probability_preview(
    payload: GoalProbabilityPreviewRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[GoalProbabilityResponse]:
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    data = await InsightsService.preview_goal_probability(
        session,
        current_user.id,
        clock,
        payload,
    )
    return SuccessEnvelope(data=data)
