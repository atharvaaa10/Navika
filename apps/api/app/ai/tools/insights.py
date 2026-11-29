"""Read-only Phase 10 AI Assistant tools for SIP health, benchmark comparison, cost drag, and goal probability."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.tools.registry import Tool, ToolContext
from app.core.constants import COST_DRAG_DEFAULT_YEARS
from app.core.errors import AppError
from app.schemas.insights import GoalProbabilityRequest
from app.services.insights_service import InsightsService


def _app_error_dict(exc: AppError) -> dict[str, Any]:
    return {"error": {"code": exc.code, "message": exc.message}}


class GetSipHealthArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(description="UUID of the portfolio to inspect SIP health for")


async def handle_get_sip_health(args: GetSipHealthArgs, ctx: ToolContext) -> dict[str, Any]:
    try:
        pid = uuid.UUID(args.portfolio_id)
    except ValueError:
        return {
            "error": {
                "code": "PORTFOLIO_NOT_FOUND",
                "message": f"Invalid portfolio ID: {args.portfolio_id}",
            }
        }

    async with ctx.session_factory() as session:
        try:
            res = await InsightsService.get_sip_health(session, pid, ctx.user_id, ctx.clock)
        except AppError as exc:
            return _app_error_dict(exc)
        return res.model_dump()


class CompareBenchmarkArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(description="UUID of the portfolio to compare")
    scheme_code: int = Field(description="AMFI scheme code of the benchmark fund")


async def handle_compare_benchmark(args: CompareBenchmarkArgs, ctx: ToolContext) -> dict[str, Any]:
    try:
        pid = uuid.UUID(args.portfolio_id)
    except ValueError:
        return {
            "error": {
                "code": "PORTFOLIO_NOT_FOUND",
                "message": f"Invalid portfolio ID: {args.portfolio_id}",
            }
        }

    async with ctx.session_factory() as session:
        try:
            res = await InsightsService.get_benchmark_comparison(
                session, pid, ctx.user_id, args.scheme_code, ctx.clock
            )
        except AppError as exc:
            return _app_error_dict(exc)
        return res.model_dump()


class GetCostDragArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(description="UUID of the portfolio to analyze cost drag for")
    years: int = Field(
        default=COST_DRAG_DEFAULT_YEARS,
        description="Compounding horizon in whole years (1 to 40, default 20).",
    )


async def handle_get_cost_drag(args: GetCostDragArgs, ctx: ToolContext) -> dict[str, Any]:
    try:
        pid = uuid.UUID(args.portfolio_id)
    except ValueError:
        return {
            "error": {
                "code": "PORTFOLIO_NOT_FOUND",
                "message": f"Invalid portfolio ID: {args.portfolio_id}",
            }
        }

    async with ctx.session_factory() as session:
        try:
            res = await InsightsService.get_portfolio_cost_drag(
                session, pid, ctx.user_id, ctx.clock, years=args.years
            )
        except AppError as exc:
            return _app_error_dict(exc)
        return res.model_dump()


class GetGoalProbabilityArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal_id: str = Field(description="UUID of the saved financial goal")


async def handle_get_goal_probability(
    args: GetGoalProbabilityArgs, ctx: ToolContext
) -> dict[str, Any]:
    try:
        gid = uuid.UUID(args.goal_id)
    except ValueError:
        return {
            "error": {
                "code": "GOAL_NOT_FOUND",
                "message": f"Invalid goal ID: {args.goal_id}",
            }
        }

    async with ctx.session_factory() as session:
        try:
            res = await InsightsService.get_goal_probability(
                session,
                gid,
                ctx.user_id,
                ctx.clock,
                GoalProbabilityRequest(),
            )
        except AppError as exc:
            return _app_error_dict(exc)
        return res.model_dump()


get_sip_health_tool = Tool(
    name="get_sip_health",
    description="Evaluate SIP adherence percentages, streaks, missed installments, and health labels for a portfolio.",
    args_model=GetSipHealthArgs,
    handler=handle_get_sip_health,
)

compare_benchmark_tool = Tool(
    name="compare_benchmark",
    description="Compare a portfolio's actual cash flows and XIRR against investing those same cash flows in a tracked benchmark fund.",
    args_model=CompareBenchmarkArgs,
    handler=handle_compare_benchmark,
)

get_cost_drag_tool = Tool(
    name="get_cost_drag",
    description="Calculate annual rupee expense and multi-year compounding cost drag using user-entered fund TER values.",
    args_model=GetCostDragArgs,
    handler=handle_get_cost_drag,
)

get_goal_probability_tool = Tool(
    name="get_goal_probability",
    description="Run deterministic-seed Monte Carlo simulation to estimate probability and p10/p50/p90 outcomes for a saved goal.",
    args_model=GetGoalProbabilityArgs,
    handler=handle_get_goal_probability,
)
