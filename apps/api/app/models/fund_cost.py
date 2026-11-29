"""User-entered expense ratio inputs for mutual fund cost drag analysis."""

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.fund import Fund


class FundCostInput(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """User-entered Total Expense Ratio (%) for a specific fund scheme."""

    __tablename__ = "fund_cost_inputs"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    fund_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("funds.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    expense_ratio_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)

    fund: Mapped["Fund"] = relationship("Fund")

    __table_args__ = (
        UniqueConstraint("user_id", "fund_id", name="uq_fund_cost_inputs_user_fund"),
        CheckConstraint(
            "expense_ratio_pct >= 0 AND expense_ratio_pct <= 5",
            name="ck_fund_cost_inputs_ter_range",
        ),
    )
