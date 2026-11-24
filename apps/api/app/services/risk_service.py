"""Orchestration service for 4-factor risk scoring at portfolio and cross-portfolio scopes."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import PortfolioNotFoundError
from app.repositories.portfolios import PortfolioRepository
from app.services.risk import RiskInputPosition, RiskScoreResult, score_risk
from app.services.valuation_service import ValuationService

KOLKATA_TZ = ZoneInfo("Asia/Kolkata")


class RiskService:
    """Service evaluating portfolio and aggregate risk scores."""

    def __init__(
        self,
        session: AsyncSession,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.session = session
        self.clock = clock or (lambda: datetime.now(UTC))

    async def get_portfolio_risk(
        self, portfolio_id: UUID, user_id: UUID
    ) -> tuple[RiskScoreResult, date | None]:
        """Compute 4-factor risk score for a single portfolio."""
        portfolio = await PortfolioRepository.get_by_id(self.session, portfolio_id, user_id)
        if not portfolio:
            raise PortfolioNotFoundError("Portfolio not found")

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

        result = score_risk(positions, scope="portfolio")
        as_of = date.fromisoformat(val_resp.as_of) if val_resp.as_of else None
        return result, as_of

    async def get_risk_summary(self, user_id: UUID) -> dict[str, Any]:
        """Compute aggregate risk score across all user portfolios and per-portfolio breakdowns."""
        portfolios = await PortfolioRepository.list_by_user(
            self.session, user_id, load_targets=False
        )

        all_positions: list[RiskInputPosition] = []
        portfolio_summaries: list[dict[str, Any]] = []
        latest_as_of: date | None = None

        for p in portfolios:
            val_resp = await ValuationService.get_portfolio_valuation(
                self.session, p.id, user_id, clock=self.clock()
            )
            if val_resp.as_of:
                parsed_date = date.fromisoformat(val_resp.as_of)
                if latest_as_of is None or parsed_date > latest_as_of:
                    latest_as_of = parsed_date

            p_positions = [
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
            all_positions.extend(p_positions)

            # Per-portfolio risk evaluation
            p_risk = score_risk(p_positions, scope="portfolio")
            portfolio_summaries.append(
                {
                    "portfolio_id": p.id,
                    "portfolio_name": p.name,
                    "score": p_risk.score,
                    "label": p_risk.label,
                    "reason": p_risk.reason,
                    "total_value": p_risk.total_value,
                }
            )

        # Overall risk evaluation across merged positions
        overall_risk = score_risk(all_positions, scope="overall")

        return {
            "overall": overall_risk,
            "portfolios": portfolio_summaries,
            "as_of": latest_as_of,
        }
