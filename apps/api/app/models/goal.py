"""Goal and linked portfolio/SIP database models."""

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Numeric,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.portfolio import Portfolio
    from app.models.sip import Sip
    from app.models.user import User


class Goal(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """User financial goal with target amount, target date, and linked portfolios/SIPs."""

    __tablename__ = "goals"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    target_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    manual_current_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    manual_monthly_sip: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )

    # Relationships
    user: Mapped["User"] = relationship("User")
    portfolios: Mapped[list["Portfolio"]] = relationship(
        "Portfolio",
        secondary="goal_portfolios",
        lazy="selectin",
    )
    sips: Mapped[list["Sip"]] = relationship(
        "Sip",
        secondary="goal_sips",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "length(name) >= 1 AND length(name) <= 100",
            name="chk_goals_name_length",
        ),
        CheckConstraint("target_amount > 0", name="chk_goals_target_amount_positive"),
        CheckConstraint(
            "manual_current_value >= 0",
            name="chk_goals_manual_current_value_non_negative",
        ),
        CheckConstraint(
            "manual_monthly_sip >= 0",
            name="chk_goals_manual_monthly_sip_non_negative",
        ),
    )


class GoalPortfolio(Base):
    """Many-to-many junction between goals and portfolios."""

    __tablename__ = "goal_portfolios"

    goal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("goals.id", ondelete="CASCADE"),
        primary_key=True,
    )
    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("portfolios.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )


class GoalSip(Base):
    """Many-to-many junction between goals and systematic investment plans (SIPs)."""

    __tablename__ = "goal_sips"

    goal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("goals.id", ondelete="CASCADE"),
        primary_key=True,
    )
    sip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sips.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
