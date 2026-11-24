"""Orchestration service for portfolio rebalancing evaluation and run history."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    DISCLAIMER,
    MAX_REBALANCE_RUNS_PER_PORTFOLIO,
    REBALANCE_MIN_AMOUNT,
    REBALANCE_MIN_CLASS_DRIFT_PCT,
)
from app.core.errors import (
    PortfolioNotFoundError,
    RebalanceNoHoldingsError,
    RebalanceNoTargetsError,
    RebalanceRunNotFoundError,
)
from app.models.portfolio import Portfolio
from app.models.rebalance_run import RebalanceRun
from app.repositories.portfolios import PortfolioRepository
from app.repositories.rebalance_runs import RebalanceRunRepository
from app.services.rebalance import (
    REBALANCE_METHODOLOGY_VERSION,
    RebalanceFlags,
    RebalancePlanResult,
    allocate,
    plan_rebalance,
)
from app.services.risk import RiskInputPosition
from app.services.valuation_service import ValuationService

KOLKATA_TZ = ZoneInfo("Asia/Kolkata")


class RebalanceService:
    """Service orchestrating portfolio rebalance planning and persistent snapshots."""

    def __init__(
        self,
        session: AsyncSession,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.session = session
        self.clock = clock or (lambda: datetime.now(UTC))
        self.repo = RebalanceRunRepository(session)

    async def get_rebalance_plan(
        self, portfolio_id: UUID, user_id: UUID
    ) -> tuple[RebalancePlanResult, date | None]:
        """Compute rebalance recommendations without persisting changes."""
        portfolio = await PortfolioRepository.get_by_id(
            self.session, portfolio_id, user_id, load_targets=True
        )
        if not portfolio:
            raise PortfolioNotFoundError("Portfolio not found")

        # Extract target allocations
        targets_map: dict[str, Decimal] = {
            t.asset_class.lower(): t.target_pct for t in portfolio.targets
        }

        # Calculate live portfolio valuation
        val_resp = await ValuationService.get_portfolio_valuation(
            self.session, portfolio_id, user_id, clock=self.clock()
        )

        positions = [
            RiskInputPosition(
                scheme_code=item.scheme_code,
                name=item.fund.name,
                asset_class=item.fund.asset_class,
                sub_category=item.fund.sub_category,
                current_value=Decimal(item.current_value),
                nav_source=item.nav_source,
                is_stale=item.is_stale,
            )
            for item in val_resp.items
        ]

        allocation = allocate(positions)

        fallback_count = sum(1 for it in val_resp.items if it.nav_source == "fallback_cost")
        stale_count = sum(1 for it in val_resp.items if it.is_stale)
        flags = RebalanceFlags(
            fallback_positions=fallback_count,
            stale_positions=stale_count,
        )

        plan = plan_rebalance(allocation, targets_map, flags)
        as_of = date.fromisoformat(val_resp.as_of) if val_resp.as_of else None
        return plan, as_of

    async def save_rebalance_run(
        self, portfolio_id: UUID, user_id: UUID
    ) -> RebalanceRun:
        """Lock portfolio row, compute rebalance plan, and save historical snapshot."""
        # Row-lock portfolio to prevent concurrent saves
        stmt = (
            select(Portfolio.id)
            .where(Portfolio.id == portfolio_id, Portfolio.user_id == user_id)
            .with_for_update()
        )
        lock_res = await self.session.execute(stmt)
        if not lock_res.scalar_one_or_none():
            raise PortfolioNotFoundError("Portfolio not found")

        plan, as_of = await self.get_rebalance_plan(portfolio_id, user_id)

        if plan.reason == "NO_TARGETS":
            raise RebalanceNoTargetsError("Portfolio has no target allocations set")
        if plan.reason == "NO_HOLDINGS":
            raise RebalanceNoHoldingsError("Portfolio has no open holdings")

        # Snapshot of all inputs and outputs for persistent historical audit
        snapshot: dict[str, Any] = {
            "as_of": as_of.isoformat() if as_of else None,
            "total_value": str(plan.total_value),
            "drift_score": str(plan.drift_score) if plan.drift_score is not None else None,
            "thresholds": {
                "min_amount": str(plan.thresholds.min_amount),
                "min_class_drift_pct": str(plan.thresholds.min_class_drift_pct),
            },
            "rows": [
                {
                    "asset_class": r.asset_class,
                    "has_target": r.has_target,
                    "current_value": str(r.current_value),
                    "current_pct": str(r.current_pct),
                    "target_pct": str(r.target_pct),
                    "target_value": str(r.target_value),
                    "difference": str(r.difference),
                    "class_drift": str(r.class_drift),
                    "action": r.action,
                    "amount": str(r.amount) if r.amount is not None else None,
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
            "flags": {
                "fallback_positions": plan.flags.fallback_positions,
                "stale_positions": plan.flags.stale_positions,
            },
            "methodology_version": plan.methodology_version,
            "disclaimer": plan.disclaimer,
        }

        run = await self.repo.save_run(
            portfolio_id=portfolio_id,
            as_of=as_of,
            total_value=plan.total_value,
            drift_score=plan.drift_score or Decimal("0.0000"),
            suggestions_count=len(plan.suggestions),
            methodology_version=plan.methodology_version,
            snapshot=snapshot,
        )
        await self.session.commit()
        return run

    async def list_runs(
        self, portfolio_id: UUID, user_id: UUID, limit: int = 20, offset: int = 0
    ) -> tuple[list[RebalanceRun], bool]:
        """Fetch saved rebalance history newest first."""
        portfolio = await PortfolioRepository.get_by_id(self.session, portfolio_id, user_id)
        if not portfolio:
            raise PortfolioNotFoundError("Portfolio not found")
        return await self.repo.list_runs(portfolio_id, limit=limit, offset=offset)

    async def get_run(
        self, portfolio_id: UUID, user_id: UUID, run_id: UUID
    ) -> RebalanceRun:
        """Fetch single historical rebalance run."""
        portfolio = await PortfolioRepository.get_by_id(self.session, portfolio_id, user_id)
        if not portfolio:
            raise PortfolioNotFoundError("Portfolio not found")
        run = await self.repo.get_run(portfolio_id, run_id)
        if not run:
            raise RebalanceRunNotFoundError("Rebalance run not found")
        return run

    async def delete_run(
        self, portfolio_id: UUID, user_id: UUID, run_id: UUID
    ) -> None:
        """Delete historical rebalance run."""
        portfolio = await PortfolioRepository.get_by_id(self.session, portfolio_id, user_id)
        if not portfolio:
            raise PortfolioNotFoundError("Portfolio not found")
        deleted = await self.repo.delete_run(portfolio_id, run_id)
        if not deleted:
            raise RebalanceRunNotFoundError("Rebalance run not found")
        await self.session.commit()
