"""REST API router for portfolio rebalance recommendations and persistent run history."""

import datetime as dt
from uuid import UUID

import redis.asyncio as redis_async
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_clock, get_current_user, get_db_session, get_redis_client
from app.core.constants import ANALYTICS_REQUESTS_PER_MIN
from app.core.errors import RateLimitedError
from app.models.user import User
from app.schemas.envelope import SuccessEnvelope
from app.schemas.rebalance import (
    RebalanceFlagsSchema,
    RebalanceResponse,
    RebalanceRowSchema,
    RebalanceRunDetailResponse,
    RebalanceRunsListResponse,
    RebalanceRunSummarySchema,
    RebalanceSuggestionSchema,
    RebalanceThresholdsSchema,
)
from app.services.rate_limit import check_rate_limit
from app.services.rebalance_service import RebalanceService

router = APIRouter(tags=["rebalance"])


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


@router.get(
    "/portfolios/{portfolio_id}/rebalance",
    summary="Compute live portfolio rebalance recommendation",
)
async def get_portfolio_rebalance(
    portfolio_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[RebalanceResponse]:
    """Compute current asset allocation against saved targets and return drift & suggestions."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = RebalanceService(session, clock=lambda: clock)
    plan, as_of = await service.get_rebalance_plan(portfolio_id, current_user.id)

    payload = RebalanceResponse(
        portfolio_id=str(portfolio_id),
        as_of=as_of.isoformat() if as_of else None,
        total_value=str(plan.total_value),
        drift_score=str(plan.drift_score) if plan.drift_score is not None else None,
        reason=plan.reason,
        thresholds=RebalanceThresholdsSchema(
            min_amount=str(plan.thresholds.min_amount),
            min_class_drift_pct=str(plan.thresholds.min_class_drift_pct),
        ),
        rows=[
            RebalanceRowSchema(
                asset_class=r.asset_class,
                has_target=r.has_target,
                current_value=str(r.current_value),
                current_pct=str(r.current_pct),
                target_pct=str(r.target_pct),
                target_value=str(r.target_value),
                difference=str(r.difference),
                class_drift=str(r.class_drift),
                action=r.action,
                amount=str(r.amount) if r.amount is not None else None,
            )
            for r in plan.rows
        ],
        suggestions=[
            RebalanceSuggestionSchema(
                asset_class=s.asset_class,
                action=s.action,
                amount=str(s.amount),
                reason=s.reason,
            )
            for s in plan.suggestions
        ],
        flags=RebalanceFlagsSchema(
            fallback_positions=plan.flags.fallback_positions,
            stale_positions=plan.flags.stale_positions,
        ),
        methodology_version=plan.methodology_version,
        disclaimer=plan.disclaimer,
    )
    return SuccessEnvelope(data=payload)


@router.post(
    "/portfolios/{portfolio_id}/rebalance-runs",
    summary="Save a rebalance run snapshot under portfolio row lock",
    status_code=status.HTTP_201_CREATED,
)
async def save_portfolio_rebalance_run(
    portfolio_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[RebalanceRunSummarySchema]:
    """Compute rebalancing under a row lock and persist snapshot into rebalance_runs table."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = RebalanceService(session, clock=lambda: clock)
    run = await service.save_rebalance_run(portfolio_id, current_user.id)

    payload = RebalanceRunSummarySchema(
        id=str(run.id),
        portfolio_id=str(run.portfolio_id),
        created_at=run.created_at.isoformat(),
        as_of=run.as_of.isoformat() if run.as_of else None,
        total_value=str(run.total_value),
        drift_score=str(run.drift_score),
        suggestions_count=run.suggestions_count,
        methodology_version=run.methodology_version,
    )
    return SuccessEnvelope(data=payload)


@router.get(
    "/portfolios/{portfolio_id}/rebalance-runs",
    summary="List saved historical rebalance runs",
)
async def list_portfolio_rebalance_runs(
    portfolio_id: UUID,
    response: Response,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[RebalanceRunsListResponse]:
    """Fetch chronological history of saved rebalance runs (newest first)."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = RebalanceService(session, clock=lambda: clock)
    runs, has_more = await service.list_runs(
        portfolio_id, current_user.id, limit=limit, offset=offset
    )

    items = [
        RebalanceRunSummarySchema(
            id=str(r.id),
            portfolio_id=str(r.portfolio_id),
            created_at=r.created_at.isoformat(),
            as_of=r.as_of.isoformat() if r.as_of else None,
            total_value=str(r.total_value),
            drift_score=str(r.drift_score),
            suggestions_count=r.suggestions_count,
            methodology_version=r.methodology_version,
        )
        for r in runs
    ]
    return SuccessEnvelope(data=RebalanceRunsListResponse(items=items, has_more=has_more))


@router.get(
    "/portfolios/{portfolio_id}/rebalance-runs/{run_id}",
    summary="Get single historical rebalance run with full snapshot",
)
async def get_portfolio_rebalance_run(
    portfolio_id: UUID,
    run_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[RebalanceRunDetailResponse]:
    """Retrieve full snapshot payload of a specific saved rebalance run."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = RebalanceService(session, clock=lambda: clock)
    run = await service.get_run(portfolio_id, current_user.id, run_id)

    payload = RebalanceRunDetailResponse(
        id=str(run.id),
        portfolio_id=str(run.portfolio_id),
        created_at=run.created_at.isoformat(),
        as_of=run.as_of.isoformat() if run.as_of else None,
        total_value=str(run.total_value),
        drift_score=str(run.drift_score),
        suggestions_count=run.suggestions_count,
        methodology_version=run.methodology_version,
        snapshot=run.snapshot,
    )
    return SuccessEnvelope(data=payload)


@router.delete(
    "/portfolios/{portfolio_id}/rebalance-runs/{run_id}",
    summary="Delete single historical rebalance run",
)
async def delete_portfolio_rebalance_run(
    portfolio_id: UUID,
    run_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[dict[str, bool]]:
    """Delete a historical rebalance run."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = RebalanceService(session, clock=lambda: clock)
    await service.delete_run(portfolio_id, current_user.id, run_id)
    return SuccessEnvelope(data={"deleted": True})
