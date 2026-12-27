"""create daily meal and weight logs"""

import sqlalchemy as sa
from alembic import op

revision: str = "6bc85124b931"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "daily_log",
        sa.Column("kcal", sa.Float(), nullable=True),
        sa.Column("protein_g", sa.Float(), nullable=True),
        sa.Column("carbs_g", sa.Float(), nullable=True),
        sa.Column("fat_g", sa.Float(), nullable=True),
        sa.Column("fibre_g", sa.Float(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("raw_notes", sa.String(), nullable=True),
        sa.Column("source_file", sa.String(), nullable=True),
        sa.CheckConstraint("carbs_g >= 0", name=op.f("ck_daily_log_carbs_g")),
        sa.CheckConstraint("fat_g >= 0", name=op.f("ck_daily_log_fat_g")),
        sa.CheckConstraint("fibre_g >= 0", name=op.f("ck_daily_log_fibre_g")),
        sa.CheckConstraint("kcal >= 0", name=op.f("ck_daily_log_kcal")),
        sa.CheckConstraint("protein_g >= 0", name=op.f("ck_daily_log_protein_g")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_daily_log")),
        sa.UniqueConstraint("date", name=op.f("uq_daily_log_date")),
    )
    op.create_table(
        "meal_log",
        sa.Column("kcal", sa.Float(), nullable=True),
        sa.Column("protein_g", sa.Float(), nullable=True),
        sa.Column("carbs_g", sa.Float(), nullable=True),
        sa.Column("fat_g", sa.Float(), nullable=True),
        sa.Column("fibre_g", sa.Float(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("eaten_at", sa.Time(), nullable=True),
        sa.Column("meal_type", sa.String(), nullable=False),
        sa.Column("raw_text", sa.String(), nullable=False),
        sa.Column("source_file", sa.String(), nullable=True),
        sa.CheckConstraint("carbs_g >= 0", name=op.f("ck_meal_log_carbs_g")),
        sa.CheckConstraint("fat_g >= 0", name=op.f("ck_meal_log_fat_g")),
        sa.CheckConstraint("fibre_g >= 0", name=op.f("ck_meal_log_fibre_g")),
        sa.CheckConstraint("kcal >= 0", name=op.f("ck_meal_log_kcal")),
        sa.CheckConstraint("protein_g >= 0", name=op.f("ck_meal_log_protein_g")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meal_log")),
    )
    with op.batch_alter_table("meal_log", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_meal_log_date"), ["date"], unique=False)

    op.create_table(
        "weight_entry",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("kg", sa.Float(), nullable=False),
        sa.CheckConstraint("kg > 0", name=op.f("ck_weight_entry_kg")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_weight_entry")),
        sa.UniqueConstraint("date", name=op.f("uq_weight_entry_date")),
    )


def downgrade() -> None:
    op.drop_table("weight_entry")
    with op.batch_alter_table("meal_log", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_meal_log_date"))

    op.drop_table("meal_log")
    op.drop_table("daily_log")
