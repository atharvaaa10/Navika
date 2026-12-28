"""Orchestration service for financial goals, linked valuations, and SIP tracking."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    DISCLAIMER,
    GOAL_ANNUAL_RETURN_PCT,
    GOAL_MAX_AMOUNT,
    GOAL_MAX_LINKS,
    GOAL_MAX_YEARS,
    GOAL_MIN_AMOUNT,
    MAX_GOALS_PER_USER,
)
from app.core.errors import (
    GoalInvalidDateError,
    GoalLimitReachedError,
    GoalNotFoundError,
    PortfolioNotFoundError,
    SipNotFoundError,
    ValidationError,
)
from app.models.goal import Goal
from app.models.portfolio import Portfolio
from app.models.sip import Sip
from app.repositories.goals import GoalRepository
from app.repositories.portfolios import PortfolioRepository
from app.schemas.goals import (
    GoalScenarioCase,
    GoalScenarioKind,
    GoalScenarioRequest,
    GoalScenarioResponse,
)
from app.services.goal_projection import derive_goal_status, months_remaining, project
from app.services.goal_scenarios import project_scenario
from app.services.sip_schedule import compute_k, derive_status, first_due_date, planned_amount
from app.services.valuation_service import ValuationService

KOLKATA_TZ = ZoneInfo("Asia/Kolkata")


class GoalService:
    """Service managing goals, multi-portfolio valuation integration, and projection evaluation."""

    def __init__(
        self,
        session: AsyncSession,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.session = session
        self.clock = clock or (lambda: datetime.now(UTC))
        self.repo = GoalRepository(session)

    def _today_ist(self) -> date:
        return self.clock().astimezone(KOLKATA_TZ).date()

    def _validate_target_date(self, target_date: date) -> None:
        today = self._today_ist()
        if target_date <= today:
            raise GoalInvalidDateError("Target date must be in the future")
        try:
            max_future_date = date(today.year + GOAL_MAX_YEARS, today.month, today.day)
        except ValueError:
            max_future_date = date(today.year + GOAL_MAX_YEARS, today.month, 28)
        if target_date > max_future_date:
            raise GoalInvalidDateError(
                f"Target date cannot exceed {GOAL_MAX_YEARS} years into the future"
            )

    def _validate_goal_inputs(
        self,
        name: str,
        target_amount: Decimal,
        target_date: date,
        manual_current_value: Decimal,
        manual_monthly_sip: Decimal,
        portfolio_ids: list[UUID] | None,
        sip_ids: list[UUID] | None,
    ) -> None:
        clean_name = name.strip()
        if not (1 <= len(clean_name) <= 100):
            raise ValidationError("Goal name must be between 1 and 100 characters")

        if not (GOAL_MIN_AMOUNT <= target_amount <= GOAL_MAX_AMOUNT):
            raise ValidationError(
                f"Target amount must be between {GOAL_MIN_AMOUNT} and {GOAL_MAX_AMOUNT}"
            )

        if manual_current_value < Decimal("0.00"):
            raise ValidationError("Manual current value cannot be negative")

        if manual_monthly_sip < Decimal("0.00"):
            raise ValidationError("Manual monthly SIP cannot be negative")

        self._validate_target_date(target_date)

        if portfolio_ids and len(portfolio_ids) > GOAL_MAX_LINKS:
            raise ValidationError(f"A goal can link at most {GOAL_MAX_LINKS} portfolios")

        if sip_ids and len(sip_ids) > GOAL_MAX_LINKS:
            raise ValidationError(f"A goal can link at most {GOAL_MAX_LINKS} SIPs")

    async def _verify_portfolio_and_sip_ownership(
        self,
        user_id: UUID,
        portfolio_ids: list[UUID] | None,
        sip_ids: list[UUID] | None,
    ) -> tuple[dict[UUID, Portfolio], dict[UUID, Sip]]:
        """Verify all referenced portfolios and SIPs belong to user; return loaded entities."""
        p_entities: dict[UUID, Portfolio] = {}
        s_entities: dict[UUID, Sip] = {}

        if portfolio_ids:
            p_entities = await self.repo.get_portfolios_batch(portfolio_ids)
            for pid in set(portfolio_ids):
                p = p_entities.get(pid)
                if not p or p.user_id != user_id:
                    raise PortfolioNotFoundError("Portfolio not found")

        if sip_ids:
            s_entities = await self.repo.get_sips_with_pauses_batch(sip_ids)
            # Verify each SIP's parent portfolio belongs to user
            for sid in set(sip_ids):
                sip = s_entities.get(sid)
                if not sip:
                    raise SipNotFoundError("SIP not found")
                parent_p = await PortfolioRepository.get_by_id(
                    self.session, sip.portfolio_id, user_id
                )
                if not parent_p:
                    raise SipNotFoundError("SIP not found")

        return p_entities, s_entities

    async def _build_goal_detail(
        self,
        goal: Goal,
        user_id: UUID,
        linked_portfolio_ids: list[UUID],
        linked_sip_ids: list[UUID],
        portfolios_map: dict[UUID, Portfolio],
        sips_map: dict[UUID, Sip],
        shared_portfolio_ids: set[UUID],
    ) -> dict[str, Any]:
        """Compute live projection and assemble full goal response detail."""
        today = self._today_ist()
        months = months_remaining(today, goal.target_date)

        # 1. Evaluate linked portfolios valuation totals
        linked_portfolios_data: list[dict[str, Any]] = []
        linked_portfolios_val = Decimal("0.00")
        fallback_count = 0
        stale_count = 0

        for pid in linked_portfolio_ids:
            p = portfolios_map.get(pid)
            if p:
                val_resp = await ValuationService.get_portfolio_valuation(
                    self.session, p.id, user_id, clock=self.clock()
                )
                c_val = Decimal(val_resp.totals.current_value)
                linked_portfolios_val += c_val
                linked_portfolios_data.append(
                    {
                        "id": p.id,
                        "name": p.name,
                        "current_value": str(c_val),
                    }
                )
                fallback_count += sum(
                    1 for it in val_resp.items if it.nav_source == "fallback_cost"
                )
                stale_count += sum(1 for it in val_resp.items if it.is_stale)

        # 2. Evaluate linked SIPs
        linked_sips_data: list[dict[str, Any]] = []
        linked_sips_monthly = Decimal("0.00")
        has_step_up = False

        for sid in linked_sip_ids:
            sip = sips_map.get(sid)
            if sip:
                if sip.step_up_percent > Decimal("0.00"):
                    has_step_up = True

                s_status = derive_status(sip.start_date, sip.end_date, sip.pauses, today)
                if s_status == "active":
                    first_due = first_due_date(sip.start_date, sip.day_of_month)
                    k = compute_k(first_due, today)
                    monthly_used = planned_amount(sip.amount, sip.step_up_percent, k)
                else:
                    monthly_used = Decimal("0.00")

                linked_sips_monthly += monthly_used
                fund_name = sip.fund.name if sip.fund else "Unknown Fund"
                linked_sips_data.append(
                    {
                        "id": sip.id,
                        "fund_name": fund_name,
                        "status": s_status,
                        "monthly_amount_used": str(monthly_used),
                    }
                )

        # 3. Overall current value and monthly contribution
        current_val_used = goal.manual_current_value + linked_portfolios_val
        monthly_sip_used = goal.manual_monthly_sip + linked_sips_monthly

        # 4. Pure future value projection
        proj = project(
            current_value=current_val_used,
            monthly_sip=monthly_sip_used,
            target_amount=goal.target_amount,
            months=months,
        )

        status = derive_goal_status(
            current_value=current_val_used,
            projected_value=proj.projected_value,
            target_amount=goal.target_amount,
            today=today,
            target_date=goal.target_date,
        )

        shares_portfolios = any(pid in shared_portfolio_ids for pid in linked_portfolio_ids)

        return {
            "id": goal.id,
            "name": goal.name,
            "target_amount": str(goal.target_amount),
            "target_date": goal.target_date.isoformat(),
            "months_remaining": months,
            "status": status,
            "inputs": {
                "manual_current_value": str(goal.manual_current_value),
                "linked_portfolios_value": str(linked_portfolios_val),
                "current_value": str(current_val_used),
                "manual_monthly_sip": str(goal.manual_monthly_sip),
                "linked_sips_monthly": str(linked_sips_monthly),
                "monthly_sip": str(monthly_sip_used),
            },
            "projection": {
                "assumed_annual_return_pct": f"{GOAL_ANNUAL_RETURN_PCT:.2f}",
                "projected_value": str(proj.projected_value),
                "shortfall": str(proj.shortfall),
                "required_sip": str(proj.required_sip) if proj.required_sip is not None else None,
                "additional_monthly_needed": (
                    str(proj.additional_monthly_needed)
                    if proj.additional_monthly_needed is not None
                    else None
                ),
                "progress_pct": str(proj.progress_pct),
            },
            "linked_portfolios": linked_portfolios_data,
            "linked_sips": linked_sips_data,
            "flags": {
                "fallback_positions": fallback_count,
                "stale_positions": stale_count,
                "shares_portfolios": shares_portfolios,
                "has_step_up_sips": has_step_up,
            },
            "as_of": today.isoformat(),
            "disclaimer": DISCLAIMER,
            "created_at": goal.created_at.isoformat() if goal.created_at else None,
        }

    async def preview_goal(
        self,
        user_id: UUID,
        name: str,
        target_amount: Decimal,
        target_date: date,
        manual_current_value: Decimal = Decimal("0.00"),
        manual_monthly_sip: Decimal = Decimal("0.00"),
        portfolio_ids: list[UUID] | None = None,
        sip_ids: list[UUID] | None = None,
    ) -> dict[str, Any]:
        """Compute goal projection preview without writing to database."""
        self._validate_goal_inputs(
            name=name,
            target_amount=target_amount,
            target_date=target_date,
            manual_current_value=manual_current_value,
            manual_monthly_sip=manual_monthly_sip,
            portfolio_ids=portfolio_ids,
            sip_ids=sip_ids,
        )

        p_entities, s_entities = await self._verify_portfolio_and_sip_ownership(
            user_id, portfolio_ids, sip_ids
        )

        # Ephemeral goal object for calculation
        mock_goal = Goal(
            user_id=user_id,
            name=name.strip(),
            target_amount=target_amount,
            target_date=target_date,
            manual_current_value=manual_current_value,
            manual_monthly_sip=manual_monthly_sip,
        )

        return await self._build_goal_detail(
            goal=mock_goal,
            user_id=user_id,
            linked_portfolio_ids=portfolio_ids or [],
            linked_sip_ids=sip_ids or [],
            portfolios_map=p_entities,
            sips_map=s_entities,
            shared_portfolio_ids=set(),
        )

    async def create_goal(
        self,
        user_id: UUID,
        name: str,
        target_amount: Decimal,
        target_date: date,
        manual_current_value: Decimal = Decimal("0.00"),
        manual_monthly_sip: Decimal = Decimal("0.00"),
        portfolio_ids: list[UUID] | None = None,
        sip_ids: list[UUID] | None = None,
    ) -> dict[str, Any]:
        """Create new goal and link associations with user limit validation."""
        count = await self.repo.count_user_goals(user_id)
        if count >= MAX_GOALS_PER_USER:
            raise GoalLimitReachedError("Maximum number of goals reached")

        self._validate_goal_inputs(
            name=name,
            target_amount=target_amount,
            target_date=target_date,
            manual_current_value=manual_current_value,
            manual_monthly_sip=manual_monthly_sip,
            portfolio_ids=portfolio_ids,
            sip_ids=sip_ids,
        )

        p_entities, s_entities = await self._verify_portfolio_and_sip_ownership(
            user_id, portfolio_ids, sip_ids
        )

        goal = await self.repo.create_goal(
            user_id=user_id,
            name=name.strip(),
            target_amount=target_amount,
            target_date=target_date,
            manual_current_value=manual_current_value,
            manual_monthly_sip=manual_monthly_sip,
            portfolio_ids=portfolio_ids,
            sip_ids=sip_ids,
        )
        await self.session.commit()

        # Check shared portfolios across all user's goals
        all_user_goals = await self.repo.list_goals(user_id)
        all_p_map, _ = await self.repo.get_goal_links_batch([g.id for g in all_user_goals])
        p_counts: dict[UUID, int] = {}
        for p_list in all_p_map.values():
            for p_id in p_list:
                p_counts[p_id] = p_counts.get(p_id, 0) + 1
        shared_pids = {pid for pid, cnt in p_counts.items() if cnt > 1}

        return await self._build_goal_detail(
            goal=goal,
            user_id=user_id,
            linked_portfolio_ids=portfolio_ids or [],
            linked_sip_ids=sip_ids or [],
            portfolios_map=p_entities,
            sips_map=s_entities,
            shared_portfolio_ids=shared_pids,
        )

    async def get_goal(self, goal_id: UUID, user_id: UUID) -> dict[str, Any]:
        """Fetch goal by id with real-time valuation and projection."""
        goal = await self.repo.get_goal(goal_id, user_id)
        if not goal:
            raise GoalNotFoundError("Goal not found")

        p_map, s_map = await self.repo.get_goal_links_batch([goal.id])
        p_ids = p_map.get(goal.id, [])
        s_ids = s_map.get(goal.id, [])

        p_entities = await self.repo.get_portfolios_batch(p_ids)
        s_entities = await self.repo.get_sips_with_pauses_batch(s_ids)

        all_user_goals = await self.repo.list_goals(user_id)
        all_p_map, _ = await self.repo.get_goal_links_batch([g.id for g in all_user_goals])
        p_counts: dict[UUID, int] = {}
        for p_list in all_p_map.values():
            for pid in p_list:
                p_counts[pid] = p_counts.get(pid, 0) + 1
        shared_pids = {pid for pid, cnt in p_counts.items() if cnt > 1}

        return await self._build_goal_detail(
            goal=goal,
            user_id=user_id,
            linked_portfolio_ids=p_ids,
            linked_sip_ids=s_ids,
            portfolios_map=p_entities,
            sips_map=s_entities,
            shared_portfolio_ids=shared_pids,
        )

    async def compare_scenarios(
        self, goal_id: UUID, user_id: UUID, assumptions: GoalScenarioRequest
    ) -> GoalScenarioResponse:
        """Compare independent changes against the same authorized goal snapshot."""
        goal = await self.get_goal(goal_id, user_id)
        today = self._today_ist()
        saved_date = date.fromisoformat(goal["target_date"])
        target_amount = Decimal(goal["target_amount"])
        balance = Decimal(goal["inputs"]["current_value"])
        monthly_sip = Decimal(goal["inputs"]["monthly_sip"])
        zero = Decimal(0)

        cases: list[tuple[GoalScenarioKind, date, Decimal, Decimal]] = [
            ("current", saved_date, zero, zero),
        ]
        if saved_date >= today:
            if assumptions.annual_sip_step_up_pct:
                cases.append(
                    ("annual_step_up", saved_date, assumptions.annual_sip_step_up_pct, zero)
                )
            if assumptions.lump_sum:
                cases.append(("lump_sum", saved_date, zero, assumptions.lump_sum))
        if assumptions.alternate_target_date is not None:
            self._validate_target_date(assumptions.alternate_target_date)
            if assumptions.alternate_target_date == saved_date:
                raise GoalInvalidDateError("Choose a comparison date different from the saved date")
            cases.append(("alternate_date", assumptions.alternate_target_date, zero, zero))

        projections = []
        for kind, target_date, step_up, lump_sum in cases:
            months = months_remaining(today, target_date)
            result = project_scenario(
                current_value=balance,
                monthly_sip=monthly_sip,
                target_amount=target_amount,
                months=months,
                annual_return_pct=assumptions.annual_return_pct,
                inflation_pct=assumptions.inflation_pct,
                step_up_pct=step_up,
                lump_sum=lump_sum,
            )
            projections.append(
                GoalScenarioCase(
                    kind=kind,
                    target_date=target_date,
                    months=months,
                    annual_sip_step_up_pct=f"{step_up:.2f}",
                    lump_sum=f"{lump_sum:.2f}",
                    projected_value=str(result.projected_value),
                    target_at_date=str(result.target_at_date),
                    value_in_todays_rupees=str(result.value_in_todays_rupees),
                    shortfall=str(result.shortfall),
                    surplus=str(result.surplus),
                    new_contributions=str(result.new_contributions),
                )
            )

        return GoalScenarioResponse(
            as_of=today,
            current_value=f"{balance:.2f}",
            monthly_sip=f"{monthly_sip:.2f}",
            annual_return_pct=f"{assumptions.annual_return_pct:.2f}",
            inflation_pct=f"{assumptions.inflation_pct:.2f}",
            cases=projections,
        )

    async def list_goals(self, user_id: UUID) -> list[dict[str, Any]]:
        """List all user goals using batch queries (statement count independent of goal count)."""
        goals = await self.repo.list_goals(user_id)
        if not goals:
            return []

        goal_ids = [g.id for g in goals]
        p_links_map, s_links_map = await self.repo.get_goal_links_batch(goal_ids)

        all_p_ids: list[UUID] = []
        for p_list in p_links_map.values():
            all_p_ids.extend(p_list)

        all_s_ids: list[UUID] = []
        for s_list in s_links_map.values():
            all_s_ids.extend(s_list)

        portfolios_map = await self.repo.get_portfolios_batch(all_p_ids)
        sips_map = await self.repo.get_sips_with_pauses_batch(all_s_ids)

        p_counts: dict[UUID, int] = {}
        for p_list in p_links_map.values():
            for pid in p_list:
                p_counts[pid] = p_counts.get(pid, 0) + 1
        shared_pids = {pid for pid, cnt in p_counts.items() if cnt > 1}

        results: list[dict[str, Any]] = []
        for g in goals:
            g_pids = p_links_map.get(g.id, [])
            g_sids = s_links_map.get(g.id, [])
            detail = await self._build_goal_detail(
                goal=g,
                user_id=user_id,
                linked_portfolio_ids=g_pids,
                linked_sip_ids=g_sids,
                portfolios_map=portfolios_map,
                sips_map=sips_map,
                shared_portfolio_ids=shared_pids,
            )
            results.append(detail)

        return results

    async def update_goal(
        self,
        goal_id: UUID,
        user_id: UUID,
        name: str | None = None,
        target_amount: Decimal | None = None,
        target_date: date | None = None,
        manual_current_value: Decimal | None = None,
        manual_monthly_sip: Decimal | None = None,
        portfolio_ids: list[UUID] | None = None,
        sip_ids: list[UUID] | None = None,
    ) -> dict[str, Any]:
        """Update goal parameters and replace link sets if provided."""
        goal = await self.repo.get_goal(goal_id, user_id)
        if not goal:
            raise GoalNotFoundError("Goal not found")

        eff_name = name if name is not None else goal.name
        eff_target = target_amount if target_amount is not None else goal.target_amount
        eff_date = target_date if target_date is not None else goal.target_date
        eff_manual_val = (
            manual_current_value if manual_current_value is not None else goal.manual_current_value
        )
        eff_manual_sip = (
            manual_monthly_sip if manual_monthly_sip is not None else goal.manual_monthly_sip
        )

        self._validate_goal_inputs(
            name=eff_name,
            target_amount=eff_target,
            target_date=eff_date,
            manual_current_value=eff_manual_val,
            manual_monthly_sip=eff_manual_sip,
            portfolio_ids=portfolio_ids,
            sip_ids=sip_ids,
        )

        p_entities, s_entities = await self._verify_portfolio_and_sip_ownership(
            user_id, portfolio_ids, sip_ids
        )

        updated_goal = await self.repo.update_goal(
            goal=goal,
            name=eff_name.strip(),
            target_amount=eff_target,
            target_date=eff_date,
            manual_current_value=eff_manual_val,
            manual_monthly_sip=eff_manual_sip,
            portfolio_ids=portfolio_ids,
            sip_ids=sip_ids,
        )
        await self.session.commit()

        # Re-fetch links
        p_map, s_map = await self.repo.get_goal_links_batch([updated_goal.id])
        p_ids = p_map.get(updated_goal.id, [])
        s_ids = s_map.get(updated_goal.id, [])

        if portfolio_ids is not None:
            p_entities = await self.repo.get_portfolios_batch(p_ids)
        if sip_ids is not None:
            s_entities = await self.repo.get_sips_with_pauses_batch(s_ids)

        all_user_goals = await self.repo.list_goals(user_id)
        all_p_map, _ = await self.repo.get_goal_links_batch([g.id for g in all_user_goals])
        p_counts: dict[UUID, int] = {}
        for p_list in all_p_map.values():
            for pid in p_list:
                p_counts[pid] = p_counts.get(pid, 0) + 1
        shared_pids = {pid for pid, cnt in p_counts.items() if cnt > 1}

        return await self._build_goal_detail(
            goal=updated_goal,
            user_id=user_id,
            linked_portfolio_ids=p_ids,
            linked_sip_ids=s_ids,
            portfolios_map=p_entities,
            sips_map=s_entities,
            shared_portfolio_ids=shared_pids,
        )

    async def delete_goal(self, goal_id: UUID, user_id: UUID) -> None:
        """Delete goal ensuring user ownership."""
        deleted = await self.repo.delete_goal(goal_id, user_id)
        if not deleted:
            raise GoalNotFoundError("Goal not found")
        await self.session.commit()
