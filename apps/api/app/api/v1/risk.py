"""REST API router for 4-factor portfolio and cross-portfolio risk scoring."""

import datetime as dt
from uuid import UUID

import redis.asyncio as redis_async
from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_clock, get_current_user, get_db_session, get_redis_client
from app.core.constants import ANALYTICS_REQUESTS_PER_MIN
from app.core.errors import RateLimitedError
from app.models.user import User
from app.schemas.envelope import SuccessEnvelope
from app.schemas.risk import (
    LargestHoldingSchema,
    PortfolioRiskSummaryItemSchema,
    RiskFactorDetailSchema,
    RiskFlagsSchema,
    RiskResponse,
    RiskSummaryResponse,
)
from app.services.rate_limit import check_rate_limit
from app.services.risk import RiskScoreResult
from app.services.risk_service import RiskService

router = APIRouter(tags=["risk"])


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


def _serialize_risk_response(
    res: RiskScoreResult,
    as_of: dt.date | None,
    portfolio_id: UUID | None = None,
) -> RiskResponse:
    """Format pure RiskScoreResult into serialized Pydantic schema."""
    largest_holding_schema = None
    if res.largest_holding:
        largest_holding_schema = LargestHoldingSchema(
            scheme_code=res.largest_holding.scheme_code,
            name=res.largest_holding.name,
            share_pct=str(res.largest_holding.share_pct),
        )

    factors_schema = [
        RiskFactorDetailSchema(
            key=f.key,
            score=str(f.score),
            max=f.max,
            detail=f.detail,
            explanation=f.explanation,
        )
        for f in res.factors
    ]

    flags_schema = RiskFlagsSchema(
        fallback_positions=res.flags.fallback_positions,
        stale_positions=res.flags.stale_positions,
        hybrid_equity_estimated=res.flags.hybrid_equity_estimated,
    )

    return RiskResponse(
        scope=res.scope,
        portfolio_id=str(portfolio_id) if portfolio_id else None,
        as_of=as_of.isoformat() if as_of else None,
        score=res.score,
        label=res.label,
        reason=res.reason,
        total_value=str(res.total_value),
        factors=factors_schema,
        largest_holding=largest_holding_schema,
        flags=flags_schema,
        methodology_version=res.methodology_version,
        methodology_note=res.methodology_note,
        disclaimer=res.disclaimer,
    )


@router.get(
    "/risk/summary",
    summary="Get cross-portfolio aggregate risk score and per-portfolio breakdown",
)
async def get_risk_summary(
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[RiskSummaryResponse]:
    """Return overall combined risk score across all user portfolios plus per-portfolio summaries."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = RiskService(session, clock=lambda: clock)
    summary_data = await service.get_risk_summary(current_user.id)

    overall_res: RiskScoreResult = summary_data["overall"]
    as_of: dt.date | None = summary_data["as_of"]
    overall_schema = _serialize_risk_response(overall_res, as_of)

    portfolios_schema = [
        PortfolioRiskSummaryItemSchema(
            portfolio_id=str(p["portfolio_id"]),
            portfolio_name=p["portfolio_name"],
            score=p["score"],
            label=p["label"],
            reason=p["reason"],
            total_value=str(p["total_value"]),
        )
        for p in summary_data["portfolios"]
    ]

    payload = RiskSummaryResponse(
        overall=overall_schema,
        portfolios=portfolios_schema,
        as_of=as_of.isoformat() if as_of else None,
    )
    return SuccessEnvelope(data=payload)


@router.get(
    "/portfolios/{portfolio_id}/risk",
    summary="Get 4-factor risk score for a single portfolio",
)
async def get_portfolio_risk(
    portfolio_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis_async.Redis = Depends(get_redis_client),
    clock: dt.datetime = Depends(get_clock),
) -> SuccessEnvelope[RiskResponse]:
    """Compute 4-factor risk score, factor breakdown, and category volatility for a portfolio."""
    await _enforce_analytics_rate_limit(redis_client, current_user.id, clock)
    response.headers["Cache-Control"] = "no-store"

    service = RiskService(session, clock=lambda: clock)
    result, as_of = await service.get_portfolio_risk(portfolio_id, current_user.id)
    payload = _serialize_risk_response(result, as_of, portfolio_id=portfolio_id)
    return SuccessEnvelope(data=payload)
