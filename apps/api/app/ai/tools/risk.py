"""4-Factor portfolio risk score read tool."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.tools.registry import Tool, ToolContext
from app.repositories.portfolios import PortfolioRepository
from app.services.risk_service import RiskService


class GetRiskScoreArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(
        description="UUID of portfolio to evaluate, or 'all' for cross-portfolio aggregated risk analysis."
    )


async def handle_get_risk_score(args: GetRiskScoreArgs, ctx: ToolContext) -> dict[str, Any]:
    async with ctx.session_factory() as session:
        risk_svc = RiskService(session, clock=lambda: ctx.clock)
        if args.portfolio_id.strip().lower() == "all":
            summary = await risk_svc.get_risk_summary(ctx.user_id)
            overall = summary["overall"]
            return {
                "scope": "all_portfolios",
                "score": overall.score,
                "label": overall.label,
                "reason": overall.reason,
                "total_value": str(overall.total_value),
                "factors": [
                    {
                        "key": f.key,
                        "score": str(f.score),
                        "max": f.max,
                        "explanation": f.explanation,
                    }
                    for f in overall.factors
                ],
                "largest_holding": {
                    "scheme_code": overall.largest_holding.scheme_code,
                    "name": overall.largest_holding.name,
                    "share_pct": str(overall.largest_holding.share_pct),
                }
                if overall.largest_holding
                else None,
                "portfolios_count": len(summary["portfolios"]),
            }

        try:
            pid = uuid.UUID(args.portfolio_id)
        except ValueError:
            return {
                "error": {
                    "code": "PORTFOLIO_NOT_FOUND",
                    "message": f"Invalid portfolio ID: {args.portfolio_id}",
                }
            }

        portfolio = await PortfolioRepository.get_by_id(session, pid, ctx.user_id)
        if not portfolio:
            return {
                "error": {
                    "code": "PORTFOLIO_NOT_FOUND",
                    "message": f"Portfolio {args.portfolio_id} not found",
                }
            }

        risk_svc = RiskService(session, clock=lambda: ctx.clock)
        res, _ = await risk_svc.get_portfolio_risk(pid, ctx.user_id)
        return {
            "portfolio_id": str(pid),
            "portfolio_name": portfolio.name,
            "score": res.score,
            "label": res.label,
            "reason": res.reason,
            "total_value": str(res.total_value),
            "factors": [
                {
                    "key": f.key,
                    "score": str(f.score),
                    "max": f.max,
                    "explanation": f.explanation,
                }
                for f in res.factors
            ],
            "largest_holding": {
                "scheme_code": res.largest_holding.scheme_code,
                "name": res.largest_holding.name,
                "share_pct": str(res.largest_holding.share_pct),
            }
            if res.largest_holding
            else None,
        }


get_risk_score_tool = Tool(
    name="get_risk_score",
    description="Calculate the 4-factor risk score (0-100: equity exposure, small-cap, concentration, volatility) and risk band for a portfolio or all portfolios.",
    args_model=GetRiskScoreArgs,
    handler=handle_get_risk_score,
)
