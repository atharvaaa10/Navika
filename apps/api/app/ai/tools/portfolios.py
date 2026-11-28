"""Portfolio and holdings read tools."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.tools.registry import Tool, ToolContext
from app.repositories.portfolios import PortfolioRepository
from app.services.transaction_service import TransactionService


class ListPortfoliosArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


async def handle_list_portfolios(_args: ListPortfoliosArgs, ctx: ToolContext) -> dict[str, Any]:
    async with ctx.session_factory() as session:
        portfolios = await PortfolioRepository.list_by_user(session, ctx.user_id)
        return {
            "portfolios": [
                {
                    "id": str(p.id),
                    "name": p.name,
                    "description": p.description,
                    "created_at": p.created_at.isoformat() if p.created_at else None,
                }
                for p in portfolios
            ],
            "total_count": len(portfolios),
        }


class GetHoldingsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(description="UUID of the portfolio to inspect holdings for")


async def handle_get_holdings(args: GetHoldingsArgs, ctx: ToolContext) -> dict[str, Any]:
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

        holdings_res = await TransactionService.get_holdings(session, pid, ctx.user_id)
        return {
            "portfolio_id": str(pid),
            "portfolio_name": portfolio.name,
            "holdings": [
                {
                    "scheme_code": h.scheme_code,
                    "name": h.fund.name if h.fund else "Unknown Fund",
                    "units": str(h.units),
                    "cost_basis": str(h.cost_basis),
                    "avg_cost": str(h.avg_cost),
                    "asset_class": h.fund.asset_class if h.fund else "other",
                    "sub_category": h.fund.sub_category if h.fund else "other",
                    "is_closed": h.is_closed,
                }
                for h in holdings_res.items
            ],
            "total_positions": len(holdings_res.items),
        }


list_portfolios_tool = Tool(
    name="list_portfolios",
    description="List all portfolios owned by the authenticated user with their IDs, names, and creation dates.",
    args_model=ListPortfoliosArgs,
    handler=handle_list_portfolios,
)

get_holdings_tool = Tool(
    name="get_holdings",
    description="Get current units, cost basis, average purchase NAV, and classification for holdings in a portfolio.",
    args_model=GetHoldingsArgs,
    handler=handle_get_holdings,
)
