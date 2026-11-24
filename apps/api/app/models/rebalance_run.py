"""Rebalance run history database model."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any, TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.portfolio import Portfolio


class RebalanceRun(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Historical snapshot record of a computed portfolio rebalance evaluation."""

    __tablename__ = "rebalance_runs"

    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("portfolios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    total_value: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    drift_score: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    suggestions_count: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default="0"
    )
    methodology_version: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=1, server_default="1"
    )
    snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB(astext_type=text("text")), nullable=False
    )

    # Relationships
    portfolio: Mapped["Portfolio"] = relationship("Portfolio")

    __table_args__ = (
        CheckConstraint("total_value >= 0", name="chk_rebalance_runs_total_value_non_negative"),
        CheckConstraint("drift_score >= 0", name="chk_rebalance_runs_drift_score_non_negative"),
        Index("ix_rebalance_runs_portfolio_created", "portfolio_id", text("created_at DESC")),
    )
