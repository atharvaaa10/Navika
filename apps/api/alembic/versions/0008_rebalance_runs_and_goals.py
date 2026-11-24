"""rebalance runs and goals

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-24 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Create rebalance_runs table
    op.create_table(
        "rebalance_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "portfolio_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("portfolios.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("as_of", sa.Date(), nullable=True),
        sa.Column("total_value", sa.Numeric(18, 2), nullable=False),
        sa.Column("drift_score", sa.Numeric(8, 4), nullable=False),
        sa.Column(
            "suggestions_count", sa.SmallInteger(), nullable=False, server_default="0"
        ),
        sa.Column(
            "methodology_version", sa.SmallInteger(), nullable=False, server_default="1"
        ),
        sa.Column(
            "snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "total_value >= 0", name="chk_rebalance_runs_total_value_non_negative"
        ),
        sa.CheckConstraint(
            "drift_score >= 0", name="chk_rebalance_runs_drift_score_non_negative"
        ),
    )
    op.create_index(
        "ix_rebalance_runs_portfolio_id", "rebalance_runs", ["portfolio_id"]
    )
    op.create_index(
        "ix_rebalance_runs_portfolio_created",
        "rebalance_runs",
        ["portfolio_id", sa.text("created_at DESC")],
    )

    # 2. Create goals table
    op.create_table(
        "goals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("target_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=False),
        sa.Column(
            "manual_current_value",
            sa.Numeric(18, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "manual_monthly_sip",
            sa.Numeric(18, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(name) >= 1 AND length(name) <= 100",
            name="chk_goals_name_length",
        ),
        sa.CheckConstraint("target_amount > 0", name="chk_goals_target_amount_positive"),
        sa.CheckConstraint(
            "manual_current_value >= 0",
            name="chk_goals_manual_current_value_non_negative",
        ),
        sa.CheckConstraint(
            "manual_monthly_sip >= 0",
            name="chk_goals_manual_monthly_sip_non_negative",
        ),
    )
    op.create_index("ix_goals_user_id", "goals", ["user_id"])

    # 3. Create goal_portfolios junction table
    op.create_table(
        "goal_portfolios",
        sa.Column(
            "goal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("goals.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "portfolio_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("portfolios.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
    )
    op.create_index(
        "ix_goal_portfolios_portfolio_id", "goal_portfolios", ["portfolio_id"]
    )

    # 4. Create goal_sips junction table
    op.create_table(
        "goal_sips",
        sa.Column(
            "goal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("goals.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "sip_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sips.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
    )
    op.create_index("ix_goal_sips_sip_id", "goal_sips", ["sip_id"])


def downgrade() -> None:
    op.drop_table("goal_sips")
    op.drop_table("goal_portfolios")
    op.drop_table("goals")
    op.drop_table("rebalance_runs")
