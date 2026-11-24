"""Repository for persisting and querying historical rebalance runs."""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import MAX_REBALANCE_RUNS_PER_PORTFOLIO
from app.models.rebalance_run import RebalanceRun


class RebalanceRunRepository:
    """Database interactions for historical portfolio rebalancing runs."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save_run(
        self,
        portfolio_id: UUID,
        as_of: date | None,
        total_value: Decimal,
        drift_score: Decimal,
        suggestions_count: int,
        methodology_version: int,
        snapshot: dict[str, Any],
    ) -> RebalanceRun:
        """Create a new rebalance run snapshot and prune oldest runs beyond limit."""
        run = RebalanceRun(
            portfolio_id=portfolio_id,
            as_of=as_of,
            total_value=total_value,
            drift_score=drift_score,
            suggestions_count=suggestions_count,
            methodology_version=methodology_version,
            snapshot=snapshot,
        )
        self.session.add(run)
        await self.session.flush()

        # Prune oldest runs beyond MAX_REBALANCE_RUNS_PER_PORTFOLIO (100)
        await self.prune_runs(portfolio_id, keep_limit=MAX_REBALANCE_RUNS_PER_PORTFOLIO)
        return run

    async def prune_runs(self, portfolio_id: UUID, keep_limit: int = 100) -> int:
        """Prune runs older than the newest keep_limit entries for the portfolio."""
        subquery = (
            select(RebalanceRun.id)
            .where(RebalanceRun.portfolio_id == portfolio_id)
            .order_by(desc(RebalanceRun.created_at))
            .offset(keep_limit)
        )
        delete_stmt = delete(RebalanceRun).where(RebalanceRun.id.in_(subquery))
        result = await self.session.execute(delete_stmt)
        return int(getattr(result, "rowcount", 0) or 0)

    async def list_runs(
        self,
        portfolio_id: UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[RebalanceRun], bool]:
        """Fetch chronological rebalance history newest first with pagination."""
        clamped_limit = min(max(1, limit), 100)
        stmt = (
            select(RebalanceRun)
            .where(RebalanceRun.portfolio_id == portfolio_id)
            .order_by(desc(RebalanceRun.created_at))
            .limit(clamped_limit + 1)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        records = list(result.scalars().all())

        has_more = len(records) > clamped_limit
        return records[:clamped_limit], has_more

    async def get_run(self, portfolio_id: UUID, run_id: UUID) -> RebalanceRun | None:
        """Fetch a specific rebalance run ensuring portfolio ownership."""
        stmt = select(RebalanceRun).where(
            RebalanceRun.portfolio_id == portfolio_id,
            RebalanceRun.id == run_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def delete_run(self, portfolio_id: UUID, run_id: UUID) -> bool:
        """Delete a specific rebalance run by id."""
        stmt = delete(RebalanceRun).where(
            RebalanceRun.portfolio_id == portfolio_id,
            RebalanceRun.id == run_id,
        )
        result = await self.session.execute(stmt)
        return int(getattr(result, "rowcount", 0) or 0) > 0
