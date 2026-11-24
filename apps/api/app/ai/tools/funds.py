"""Fund master search and detail read tools."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select

from app.ai.tools.registry import Tool, ToolContext
from app.models.fund import Fund


class SearchFundsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(description="Search keyword matching fund name, AMC, or scheme code")
    limit: int = Field(default=10, le=10, ge=1, description="Maximum results (at most 10)")


async def handle_search_funds(args: SearchFundsArgs, ctx: ToolContext) -> dict[str, Any]:
    async with ctx.session_factory() as session:
        q_clean = args.query.strip()
        stmt = select(Fund).where(Fund.is_active.is_(True))

        if q_clean.isdigit():
            stmt = stmt.where(Fund.scheme_code == int(q_clean))
        else:
            like_term = f"%{q_clean}%"
            stmt = stmt.where(
                or_(
                    Fund.name.ilike(like_term),
                    Fund.amc.ilike(like_term),
                )
            )

        stmt = stmt.order_by(Fund.name.asc()).limit(min(args.limit, 10))
        result = await session.execute(stmt)
        funds = list(result.scalars().all())

        return {
            "query": args.query,
            "results": [
                {
                    "scheme_code": f.scheme_code,
                    "name": f.name,
                    "amc": f.amc,
                    "category": f.category_raw,
                    "asset_class": f.asset_class,
                    "sub_category": f.sub_category,
                    "latest_nav": str(f.latest_nav) if f.latest_nav is not None else None,
                    "latest_nav_date": f.latest_nav_date.isoformat() if f.latest_nav_date else None,
                }
                for f in funds
            ],
            "count": len(funds),
        }


class GetFundArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scheme_code: int = Field(description="AMFI scheme code of the fund")


async def handle_get_fund(args: GetFundArgs, ctx: ToolContext) -> dict[str, Any]:
    async with ctx.session_factory() as session:
        stmt = select(Fund).where(Fund.scheme_code == args.scheme_code)
        result = await session.execute(stmt)
        f = result.scalar_one_or_none()
        if not f:
            return {
                "error": {
                    "code": "FUND_NOT_FOUND",
                    "message": f"Fund with scheme code {args.scheme_code} not found",
                }
            }

        return {
            "scheme_code": f.scheme_code,
            "name": f.name,
            "amc": f.amc,
            "category": f.category_raw,
            "scheme_type": f.scheme_type_raw,
            "plan": f.plan_type,
            "option": f.option_type,
            "asset_class": f.asset_class,
            "sub_category": f.sub_category,
            "classification_source": f.classification_source,
            "latest_nav": str(f.latest_nav) if f.latest_nav is not None else None,
            "latest_nav_date": f.latest_nav_date.isoformat() if f.latest_nav_date else None,
            "is_tracked": f.is_tracked,
            "is_active": f.is_active,
        }


search_funds_tool = Tool(
    name="search_funds",
    description="Search Indian mutual fund schemes by name, AMC, or scheme code in the official AMFI master database.",
    args_model=SearchFundsArgs,
    handler=handle_search_funds,
)

get_fund_tool = Tool(
    name="get_fund",
    description="Get metadata, SEBI asset-class classification, plan, and latest NAV for a specific mutual fund.",
    args_model=GetFundArgs,
    handler=handle_get_fund,
)
