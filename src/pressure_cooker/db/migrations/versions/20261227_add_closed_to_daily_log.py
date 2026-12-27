"""add closed to daily log"""

import sqlalchemy as sa
from alembic import op

revision: str = "a41f0c7d92be"
down_revision: str | None = "6bc85124b931"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Not a batch operation: that would rebuild the table and could lose its CHECK rules.
    op.add_column(
        "daily_log", sa.Column("closed", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    # Imported days are finished days.
    op.execute("UPDATE daily_log SET closed = 1 WHERE source_file IS NOT NULL")


def downgrade() -> None:
    op.drop_column("daily_log", "closed")
