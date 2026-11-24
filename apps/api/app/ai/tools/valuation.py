"""Valuation, value history summary, and what-if allocation tools."""

import uuid
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.tools.registry import Tool, ToolContext
from app.repositories.portfolios import PortfolioRepository
from app.services.rebalance import plan_rebalance
from app.services.valuation_service import ValuationService


class GetValuationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(
        description="UUID of a specific portfolio, or 'all' to retrieve user-wide valuation summary."
    )


async def handle_get_valuation(args: GetValuationArgs, ctx: ToolContext) -> dict[str, Any]:
    async with ctx.session_factory() as session:
        if args.portfolio_id.strip().lower() == "all":
            summary = await ValuationService.get_valuation_summary(
                session, ctx.user_id, clock=ctx.clock
            )
            xirr_obj = summary.totals.xirr
            return {
                "scope": "all_portfolios",
                "total_value": str(summary.totals.current_value),
                "cost_basis": str(summary.totals.cost_basis),
                "unrealized_gain": str(summary.totals.unrealized_gain),
                "realized_gain": str(summary.totals.realized_gain),
                "total_gain": str(summary.totals.total_gain),
                "xirr": {
                    "rate": str(xirr_obj.rate) if xirr_obj.rate is not None else None,
                    "reason": xirr_obj.reason,
                    "short_period": xirr_obj.short_period,
                    "ambiguous": xirr_obj.ambiguous,
                    "excluded_funds": xirr_obj.excluded_funds,
                },
                "flags": {
                    "fallback_positions": summary.totals.fallback_positions,
                    "stale_positions": summary.totals.stale_positions,
                },
                "portfolios_count": len(summary.portfolios),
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

        val = await ValuationService.get_portfolio_valuation(
            session, pid, user_id=ctx.user_id, clock=ctx.clock
        )
        xirr_obj = val.totals.xirr
        return {
            "portfolio_id": str(pid),
            "portfolio_name": portfolio.name,
            "as_of": val.as_of,
            "total_value": str(val.totals.current_value),
            "cost_basis": str(val.totals.cost_basis),
            "unrealized_gain": str(val.totals.unrealized_gain),
            "realized_gain": str(val.totals.realized_gain),
            "total_gain": str(val.totals.total_gain),
            "xirr": {
                "rate": str(xirr_obj.rate) if xirr_obj.rate is not None else None,
                "reason": xirr_obj.reason,
                "short_period": xirr_obj.short_period,
                "ambiguous": xirr_obj.ambiguous,
            },
            "flags": {
                "fallback_positions": val.totals.fallback_positions,
                "stale_positions": val.totals.stale_positions,
            },
            "positions": [
                {
                    "scheme_code": it.scheme_code,
                    "name": it.fund.name,
                    "units": str(it.units),
                    "nav": str(it.nav),
                    "nav_date": it.nav_date,
                    "nav_source": it.nav_source,
                    "current_value": str(it.current_value),
                    "cost_basis": str(it.cost_basis),
                    "unrealized_gain": str(it.unrealized_gain),
                    "realized_gain": str(it.realized_gain),
                    "total_gain": str(Decimal(it.unrealized_gain) + Decimal(it.realized_gain)),
                    "asset_class": it.fund.asset_class,
                    "sub_category": it.fund.sub_category,
                    "is_stale": it.is_stale,
                }
                for it in val.items
            ],
        }


class GetValueHistoryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(description="UUID of portfolio, or 'all'")
    range: str = Field(
        default="1y",
        description="Timeseries range: '1m', '6m', '1y', '3y', '5y', or 'max'. Default is '1y'.",
    )


async def handle_get_value_history(args: GetValueHistoryArgs, ctx: ToolContext) -> dict[str, Any]:
    async with ctx.session_factory() as session:
        if args.portfolio_id.strip().lower() == "all":
            portfolios = await PortfolioRepository.list_by_user(session, ctx.user_id)
            if not portfolios:
                return {"summary": "No portfolios found for user", "total_points": 0}
            pid = portfolios[0].id
        else:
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

        series_res = await ValuationService.get_value_series(
            session, pid, user_id=ctx.user_id, clock=ctx.clock, range_str=args.range
        )
        points = series_res.points
        if not points:
            return {
                "summary": "No historical valuation points available",
                "range": args.range,
                "total_points": 0,
            }

        min_pt = min(points, key=lambda p: Decimal(p.value))
        max_pt = max(points, key=lambda p: Decimal(p.value))

        return {
            "summary": "Historical valuation trajectory summary",
            "range": args.range,
            "total_points": len(points),
            "first_point": {
                "date": points[0].date,
                "current_value": str(points[0].value),
                "cost_basis": str(points[0].cost_basis),
            },
            "last_point": {
                "date": points[-1].date,
                "current_value": str(points[-1].value),
                "cost_basis": str(points[-1].cost_basis),
            },
            "min_point": {
                "date": min_pt.date,
                "current_value": str(min_pt.value),
            },
            "max_point": {
                "date": max_pt.date,
                "current_value": str(max_pt.value),
            },
        }


class AdjustmentItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_class: str = Field(description="Target asset class ('equity', 'debt', 'gold')")
    delta_amount: str = Field(
        description="Signed amount in INR to adjust, e.g. '10000.00' or '-5000.00'"
    )


class WhatIfAllocationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str = Field(
        description="UUID of portfolio to simulate hypothetical adjustments on"
    )
    adjustments: list[AdjustmentItem] = Field(
        max_length=5,
        description="List of at most 5 asset-class adjustments to simulate on in-memory positions.",
    )


async def handle_what_if_allocation(args: WhatIfAllocationArgs, ctx: ToolContext) -> dict[str, Any]:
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

        val = await ValuationService.get_portfolio_valuation(
            session, pid, user_id=ctx.user_id, clock=ctx.clock
        )
        targets_list = await PortfolioRepository.get_targets(session, pid)
        if not targets_list:
            return {
                "error": {"code": "NO_TARGETS", "message": "Portfolio has no targets configured"}
            }

        targets_dict = {t.asset_class.lower(): t.target_pct for t in targets_list}

        # Calculate current class allocation
        class_allocation: dict[str, Decimal] = {
            "equity": Decimal("0.00"),
            "debt": Decimal("0.00"),
            "gold": Decimal("0.00"),
        }
        for item in val.items:
            ac = item.fund.asset_class.lower()
            if ac in class_allocation:
                class_allocation[ac] += Decimal(item.current_value)

        # Apply in-memory adjustments
        for adj in args.adjustments:
            ac = adj.asset_class.lower().strip()
            if ac not in class_allocation:
                return {
                    "error": {
                        "code": "INVALID_ASSET_CLASS",
                        "message": f"Unknown asset class: {adj.asset_class}",
                    }
                }
            try:
                delta = Decimal(adj.delta_amount)
            except InvalidOperation:
                return {
                    "error": {
                        "code": "INVALID_AMOUNT",
                        "message": f"Invalid delta amount: {adj.delta_amount}",
                    }
                }

            new_val = class_allocation[ac] + delta
            if new_val < Decimal("0"):
                return {
                    "error": {
                        "code": "INVALID_ADJUSTMENT",
                        "message": f"Adjustment would make asset class '{ac}' negative ({new_val})",
                    }
                }
            class_allocation[ac] = new_val

        # Run pure rebalance planning on in-memory allocation
        plan = plan_rebalance(class_allocation, targets_dict)

        return {
            "portfolio_id": str(pid),
            "simulated_total_value": str(plan.total_value),
            "simulated_drift_score": str(plan.drift_score)
            if plan.drift_score is not None
            else None,
            "rows": [
                {
                    "asset_class": r.asset_class,
                    "current_value": str(r.current_value),
                    "current_pct": str(r.current_pct),
                    "target_pct": str(r.target_pct),
                    "target_value": str(r.target_value),
                    "difference": str(r.difference),
                    "class_drift": str(r.class_drift),
                    "action": r.action,
                    "amount": str(r.amount),
                }
                for r in plan.rows
            ],
            "suggestions": [
                {
                    "asset_class": s.asset_class,
                    "action": s.action,
                    "amount": str(s.amount),
                    "reason": s.reason,
                }
                for s in plan.suggestions
            ],
        }


get_valuation_tool = Tool(
    name="get_valuation",
    description="Retrieve real-time valuation, cost basis, unrealized/realized gains, XIRR, and positions for a portfolio or all portfolios.",
    args_model=GetValuationArgs,
    handler=handle_get_valuation,
)

get_value_history_tool = Tool(
    name="get_value_history",
    description="Retrieve a statistical trajectory summary (first, last, min, max points) of historical valuation over time.",
    args_model=GetValueHistoryArgs,
    handler=handle_get_value_history,
)

what_if_allocation_tool = Tool(
    name="what_if_allocation",
    description="Simulate hypothetical capital adjustments across asset classes in-memory and evaluate resulting drift and rebalance suggestions.",
    args_model=WhatIfAllocationArgs,
    handler=handle_what_if_allocation,
)
