"""fund_cost_inputs table for Phase 10 cost drag analysis

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-29 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fund_cost_inputs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "fund_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("funds.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expense_ratio_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("user_id", "fund_id", name="uq_fund_cost_inputs_user_fund"),
        sa.CheckConstraint(
            "expense_ratio_pct >= 0 AND expense_ratio_pct <= 5",
            name="ck_fund_cost_inputs_ter_range",
        ),
    )
    op.create_index("ix_fund_cost_inputs_user_id", "fund_cost_inputs", ["user_id"])
    op.create_index("ix_fund_cost_inputs_fund_id", "fund_cost_inputs", ["fund_id"])


def downgrade() -> None:
    op.drop_index("ix_fund_cost_inputs_fund_id", table_name="fund_cost_inputs")
    op.drop_index("ix_fund_cost_inputs_user_id", table_name="fund_cost_inputs")
    op.drop_table("fund_cost_inputs")
