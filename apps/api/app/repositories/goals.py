"""Repository for goals and batch-loaded portfolio/SIP associations."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.goal import Goal, GoalPortfolio, GoalSip
from app.models.portfolio import Portfolio
from app.models.sip import Sip


class GoalRepository:
    """Database interactions for goals and their associated link sets."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def count_user_goals(self, user_id: UUID) -> int:
        """Count total goals created by user."""
        stmt = select(func.count(Goal.id)).where(Goal.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one() or 0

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
    ) -> Goal:
        """Persist a new goal and its link associations."""
        goal = Goal(
            user_id=user_id,
            name=name,
            target_amount=target_amount,
            target_date=target_date,
            manual_current_value=manual_current_value,
            manual_monthly_sip=manual_monthly_sip,
        )
        self.session.add(goal)
        await self.session.flush()

        if portfolio_ids:
            unique_pids = set(portfolio_ids)
            for pid in unique_pids:
                self.session.add(GoalPortfolio(goal_id=goal.id, portfolio_id=pid))

        if sip_ids:
            unique_sids = set(sip_ids)
            for sid in unique_sids:
                self.session.add(GoalSip(goal_id=goal.id, sip_id=sid))

        await self.session.flush()
        return goal

    async def get_goal(self, goal_id: UUID, user_id: UUID) -> Goal | None:
        """Fetch goal by id ensuring user ownership."""
        stmt = select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_goals(self, user_id: UUID) -> list[Goal]:
        """Fetch all goals belonging to a user ordered by target_date."""
        stmt = select(Goal).where(Goal.user_id == user_id).order_by(Goal.target_date.asc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def update_goal(
        self,
        goal: Goal,
        name: str | None = None,
        target_amount: Decimal | None = None,
        target_date: date | None = None,
        manual_current_value: Decimal | None = None,
        manual_monthly_sip: Decimal | None = None,
        portfolio_ids: list[UUID] | None = None,
        sip_ids: list[UUID] | None = None,
    ) -> Goal:
        """Update goal attributes and replace link sets if provided."""
        if name is not None:
            goal.name = name
        if target_amount is not None:
            goal.target_amount = target_amount
        if target_date is not None:
            goal.target_date = target_date
        if manual_current_value is not None:
            goal.manual_current_value = manual_current_value
        if manual_monthly_sip is not None:
            goal.manual_monthly_sip = manual_monthly_sip

        if portfolio_ids is not None:
            # Replace portfolio links
            await self.session.execute(
                delete(GoalPortfolio).where(GoalPortfolio.goal_id == goal.id)
            )
            for pid in set(portfolio_ids):
                self.session.add(GoalPortfolio(goal_id=goal.id, portfolio_id=pid))

        if sip_ids is not None:
            # Replace SIP links
            await self.session.execute(delete(GoalSip).where(GoalSip.goal_id == goal.id))
            for sid in set(sip_ids):
                self.session.add(GoalSip(goal_id=goal.id, sip_id=sid))

        await self.session.flush()
        return goal

    async def delete_goal(self, goal_id: UUID, user_id: UUID) -> bool:
        """Delete goal ensuring user ownership."""
        stmt = delete(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
        result = await self.session.execute(stmt)
        return int(getattr(result, "rowcount", 0) or 0) > 0

    async def get_goal_links_batch(
        self, goal_ids: list[UUID]
    ) -> tuple[dict[UUID, list[UUID]], dict[UUID, list[UUID]]]:
        """Load portfolio and SIP link IDs for a batch of goals in 2 statement queries."""
        if not goal_ids:
            return {}, {}

        # 1 query for portfolios
        stmt_p = select(GoalPortfolio.goal_id, GoalPortfolio.portfolio_id).where(
            GoalPortfolio.goal_id.in_(goal_ids)
        )
        res_p = await self.session.execute(stmt_p)
        portfolios_map: dict[UUID, list[UUID]] = {gid: [] for gid in goal_ids}
        for gid, pid in res_p.fetchall():
            portfolios_map[gid].append(pid)

        # 1 query for sips
        stmt_s = select(GoalSip.goal_id, GoalSip.sip_id).where(GoalSip.goal_id.in_(goal_ids))
        res_s = await self.session.execute(stmt_s)
        sips_map: dict[UUID, list[UUID]] = {gid: [] for gid in goal_ids}
        for gid, sid in res_s.fetchall():
            sips_map[gid].append(sid)

        return portfolios_map, sips_map

    async def get_portfolios_batch(self, portfolio_ids: list[UUID]) -> dict[UUID, Portfolio]:
        """Load portfolio entities in one query."""
        if not portfolio_ids:
            return {}
        stmt = select(Portfolio).where(Portfolio.id.in_(set(portfolio_ids)))
        result = await self.session.execute(stmt)
        return {p.id: p for p in result.scalars().all()}

    async def get_sips_with_pauses_batch(self, sip_ids: list[UUID]) -> dict[UUID, Sip]:
        """Load SIP entities with pauses and fund relations in one query."""
        if not sip_ids:
            return {}
        stmt = (
            select(Sip)
            .options(selectinload(Sip.pauses), selectinload(Sip.fund))
            .where(Sip.id.in_(set(sip_ids)))
        )
        result = await self.session.execute(stmt)
        return {s.id: s for s in result.scalars().all()}
