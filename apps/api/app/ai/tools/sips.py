"""SIP listing read tool."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.tools.registry import Tool, ToolContext


class ListSipsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(description="UUID of the portfolio to inspect recurring SIPs for")


async def handle_list_sips(args: ListSipsArgs, ctx: ToolContext) -> dict[str, Any]:
    from app.core.errors import PortfolioNotFoundError
    from app.services.sip_service import SipService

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
            sips = await SipService.list_sips(session, pid, ctx.user_id, clock=lambda: ctx.clock)
        except PortfolioNotFoundError:
            return {
                "error": {
                    "code": "PORTFOLIO_NOT_FOUND",
                    "message": f"Portfolio {args.portfolio_id} not found",
                }
            }
        return {
            "portfolio_id": str(pid),
            "sips": [
                {
                    "id": str(s.id),
                    "scheme_code": s.fund.scheme_code,
                    "fund_name": s.fund.name,
                    "amount": str(s.amount),
                    "day_of_month": s.day_of_month,
                    "start_date": s.start_date.isoformat(),
                    "end_date": s.end_date.isoformat() if s.end_date else None,
                    "step_up_percent": str(s.step_up_percent) if s.step_up_percent else "0.00",
                    "status": s.status,
                }
                for s in sips
            ],
            "total_sips": len(sips),
        }


list_sips_tool = Tool(
    name="list_sips",
    description="List active and scheduled recurring Systematic Investment Plans (SIPs) for a portfolio.",
    args_model=ListSipsArgs,
    handler=handle_list_sips,
)
