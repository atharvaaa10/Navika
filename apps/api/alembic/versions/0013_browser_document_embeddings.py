"""Store browser-generated document embeddings separately from server embeddings."""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_chunks", sa.Column("browser_embedding", Vector(384), nullable=True))
    op.add_column("document_chunks", sa.Column("browser_embedding_model", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("document_chunks", "browser_embedding_model")
    op.drop_column("document_chunks", "browser_embedding")
