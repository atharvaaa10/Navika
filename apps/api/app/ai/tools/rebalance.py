"""Rebalancing suggestions read tool."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.tools.registry import Tool, ToolContext
from app.repositories.portfolios import PortfolioRepository
from app.services.rebalance_service import RebalanceService


class GetRebalanceSuggestionsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(description="UUID of portfolio to compute rebalance suggestions for")


async def handle_get_rebalance_suggestions(
    args: GetRebalanceSuggestionsArgs, ctx: ToolContext
) -> dict[str, Any]:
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
        portfolio = await PortfolioRepository.get_by_id(session, pid, ctx.user_id)
        if not portfolio:
            return {
                "error": {
                    "code": "PORTFOLIO_NOT_FOUND",
                    "message": f"Portfolio {args.portfolio_id} not found",
                }
            }

        rebal_svc = RebalanceService(session, clock=lambda: ctx.clock)
        res, _ = await rebal_svc.get_rebalance_plan(pid, ctx.user_id)
        return {
            "portfolio_id": str(pid),
            "total_value": str(res.total_value),
            "drift_score": str(res.drift_score) if res.drift_score is not None else None,
            "reason": res.reason,
            "thresholds": {
                "min_amount": str(res.thresholds.min_amount),
                "min_class_drift_pct": str(res.thresholds.min_class_drift_pct),
            },
            "rows": [
                {
                    "asset_class": r.asset_class,
                    "has_target": r.has_target,
                    "current_value": str(r.current_value),
                    "current_pct": str(r.current_pct),
                    "target_pct": str(r.target_pct),
                    "target_value": str(r.target_value),
                    "difference": str(r.difference),
                    "class_drift": str(r.class_drift),
                    "action": r.action,
                    "amount": str(r.amount),
                }
                for r in res.rows
            ],
            "suggestions": [
                {
                    "asset_class": s.asset_class,
                    "action": s.action,
                    "amount": str(s.amount),
                    "reason": s.reason,
                }
                for s in res.suggestions
            ],
        }


get_rebalance_suggestions_tool = Tool(
    name="get_rebalance_suggestions",
    description="Calculate asset class allocation drift against target percentages and generate actionable buy/sell suggestions.",
    args_model=GetRebalanceSuggestionsArgs,
    handler=handle_get_rebalance_suggestions,
)
