"""Repository for user-entered FundCostInput records."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.fund_cost import FundCostInput


class FundCostRepository:
    """Thin database access layer for user-scoped expense ratio overrides."""

    @staticmethod
    async def list_by_user(session: AsyncSession, user_id: UUID) -> list[FundCostInput]:
        """List all user-entered fund cost inputs with eagerly loaded Fund."""
        stmt = (
            select(FundCostInput)
            .where(FundCostInput.user_id == user_id)
            .options(selectinload(FundCostInput.fund))
            .order_by(FundCostInput.updated_at.desc())
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def get_map_for_user(
        session: AsyncSession,
        user_id: UUID,
        fund_ids: list[UUID],
    ) -> dict[UUID, Decimal]:
        """Load expense_ratio_pct map for a batch of fund_ids in one query."""
        if not fund_ids:
            return {}
        stmt = select(FundCostInput.fund_id, FundCostInput.expense_ratio_pct).where(
            FundCostInput.user_id == user_id,
            FundCostInput.fund_id.in_(fund_ids),
        )
        res = await session.execute(stmt)
        return {row[0]: Decimal(row[1]) for row in res.all()}

    @staticmethod
    async def upsert(
        session: AsyncSession,
        *,
        user_id: UUID,
        fund_id: UUID,
        expense_ratio_pct: Decimal,
    ) -> FundCostInput:
        """Insert or update expense_ratio_pct for (user_id, fund_id)."""
        import uuid

        ins = pg_insert(FundCostInput).values(
            id=uuid.uuid4(),
            user_id=user_id,
            fund_id=fund_id,
            expense_ratio_pct=expense_ratio_pct,
        )
        stmt = ins.on_conflict_do_update(
            constraint="uq_fund_cost_inputs_user_fund",
            set_={"expense_ratio_pct": ins.excluded.expense_ratio_pct},
        )
        await session.execute(stmt)
        await session.flush()

        fetch = (
            select(FundCostInput)
            .where(FundCostInput.user_id == user_id, FundCostInput.fund_id == fund_id)
            .options(selectinload(FundCostInput.fund))
        )
        res = await session.execute(fetch)
        return res.scalar_one()

    @staticmethod
    async def delete_by_user_fund(
        session: AsyncSession,
        *,
        user_id: UUID,
        fund_id: UUID,
    ) -> bool:
        """Delete user cost input for fund_id; return True if a row was deleted."""
        stmt = delete(FundCostInput).where(
            FundCostInput.user_id == user_id,
            FundCostInput.fund_id == fund_id,
        )
        res = await session.execute(stmt)
        await session.flush()
        return bool(getattr(res, "rowcount", 0))
