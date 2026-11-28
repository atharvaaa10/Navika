"""Goal listing, detail, and pure projection tools."""

import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.tools.registry import Tool, ToolContext
from app.services.goal_projection import months_remaining, project
from app.services.goal_service import GoalService


class ListGoalsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


async def handle_list_goals(_args: ListGoalsArgs, ctx: ToolContext) -> dict[str, Any]:
    async with ctx.session_factory() as session:
        service = GoalService(session, clock=lambda: ctx.clock)
        goals = await service.list_goals(ctx.user_id)
        return {
            "goals": [
                {
                    "id": str(g["id"]),
                    "name": g["name"],
                    "target_amount": str(g["target_amount"]),
                    "target_date": (
                        g["target_date"]
                        if isinstance(g["target_date"], str)
                        else g["target_date"].isoformat()
                    ),
                    "months_remaining": g["months_remaining"],
                    "status": g["status"],
                    "current_value": str(g["inputs"]["current_value"]),
                    "monthly_sip": str(g["inputs"]["monthly_sip"]),
                    "projected_value": str(g["projection"]["projected_value"]),
                    "shortfall": str(g["projection"]["shortfall"]),
                    "required_sip": str(g["projection"]["required_sip"]),
                    "progress_pct": str(g["projection"]["progress_pct"]),
                }
                for g in goals
            ],
            "total_goals": len(goals),
        }


class GetGoalArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal_id: str = Field(description="UUID of the financial goal")


async def handle_get_goal(args: GetGoalArgs, ctx: ToolContext) -> dict[str, Any]:
    try:
        gid = uuid.UUID(args.goal_id)
    except ValueError:
        return {"error": {"code": "GOAL_NOT_FOUND", "message": f"Invalid goal ID: {args.goal_id}"}}

    async with ctx.session_factory() as session:
        service = GoalService(session, clock=lambda: ctx.clock)
        try:
            g = await service.get_goal(gid, ctx.user_id)
        except Exception as e:
            return {"error": {"code": "GOAL_NOT_FOUND", "message": str(e)}}

        return {
            "id": str(g["id"]),
            "name": g["name"],
            "target_amount": str(g["target_amount"]),
            "target_date": (
                g["target_date"]
                if isinstance(g["target_date"], str)
                else g["target_date"].isoformat()
            ),
            "months_remaining": g["months_remaining"],
            "status": g["status"],
            "inputs": {
                "manual_current_value": str(g["inputs"]["manual_current_value"]),
                "linked_portfolios_value": str(g["inputs"]["linked_portfolios_value"]),
                "current_value": str(g["inputs"]["current_value"]),
                "manual_monthly_sip": str(g["inputs"]["manual_monthly_sip"]),
                "linked_sips_monthly": str(g["inputs"]["linked_sips_monthly"]),
                "monthly_sip": str(g["inputs"]["monthly_sip"]),
            },
            "projection": {
                "assumed_annual_return_pct": str(g["projection"]["assumed_annual_return_pct"]),
                "projected_value": str(g["projection"]["projected_value"]),
                "shortfall": str(g["projection"]["shortfall"]),
                "required_sip": str(g["projection"]["required_sip"]),
                "additional_monthly_needed": str(g["projection"]["additional_monthly_needed"]),
                "progress_pct": str(g["projection"]["progress_pct"]),
            },
            "linked_portfolios_count": len(g["linked_portfolios"]),
            "linked_sips_count": len(g["linked_sips"]),
        }


class ProjectGoalArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_value: str = Field(
        description="Initial lump sum capital amount in INR (e.g. '100000.00')"
    )
    monthly_sip: str = Field(
        description="Monthly SIP investment contribution in INR (e.g. '10000.00')"
    )
    target_amount: str = Field(description="Target goal corpus amount in INR (e.g. '250000.00')")
    months: int | None = Field(
        default=None, description="Number of months remaining until target date (1 to 720)"
    )
    target_date: str | None = Field(default=None, description="Target calendar date YYYY-MM-DD")


async def handle_project_goal(args: ProjectGoalArgs, ctx: ToolContext) -> dict[str, Any]:
    try:
        cur_val = Decimal(args.current_value)
        sip = Decimal(args.monthly_sip)
        target = Decimal(args.target_amount)
    except InvalidOperation as e:
        return {
            "error": {
                "code": "INVALID_AMOUNT",
                "message": f"Invalid numeric amount in projection: {e}",
            }
        }

    if args.months is not None:
        n = args.months
    elif args.target_date:
        try:
            t_dt = date.fromisoformat(args.target_date)
            n = months_remaining(ctx.clock.date(), t_dt)
        except Exception as e:
            return {
                "error": {
                    "code": "INVALID_DATE",
                    "message": f"Invalid target_date format or value: {e}",
                }
            }
    else:
        return {
            "error": {
                "code": "MISSING_HORIZON",
                "message": "Either 'months' or 'target_date' must be provided",
            }
        }

    res = project(current_value=cur_val, monthly_sip=sip, target_amount=target, months=n)
    return {
        "assumed_annual_return_pct": str(res.assumed_annual_return_pct),
        "months": n,
        "projected_value": str(res.projected_value),
        "shortfall": str(res.shortfall),
        "required_sip": str(res.required_sip),
        "additional_monthly_needed": str(res.additional_monthly_needed),
        "progress_pct": str(res.progress_pct),
        "status": "achieved"
        if cur_val >= target
        else ("on_track" if res.projected_value >= target else "off_track"),
    }


list_goals_tool = Tool(
    name="list_goals",
    description="List all financial goals configured by the user with their progress, projected outcomes, and status.",
    args_model=ListGoalsArgs,
    handler=handle_list_goals,
)

get_goal_tool = Tool(
    name="get_goal",
    description="Get detailed projection, linked assets, shortfall, and required SIP for a specific financial goal.",
    args_model=GetGoalArgs,
    handler=handle_get_goal,
)

project_goal_tool = Tool(
    name="project_goal",
    description="Pure simulation tool to calculate future value compounding at 12%, shortfall, and required SIP without modifying or saving any data.",
    args_model=ProjectGoalArgs,
    handler=handle_project_goal,
)
