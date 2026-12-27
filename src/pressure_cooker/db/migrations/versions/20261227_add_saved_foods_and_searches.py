"""add saved foods and searches"""

import sqlalchemy as sa
from alembic import op

revision: str = "0aa491a9f16d"
down_revision: str | None = "a41f0c7d92be"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "food_item",
        sa.Column("kcal", sa.Float(), nullable=True),
        sa.Column("protein_g", sa.Float(), nullable=True),
        sa.Column("carbs_g", sa.Float(), nullable=True),
        sa.Column("fat_g", sa.Float(), nullable=True),
        sa.Column("fibre_g", sa.Float(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("unit_grams", sa.JSON(), nullable=False),
        sa.CheckConstraint("carbs_g >= 0", name=op.f("ck_food_item_carbs_g")),
        sa.CheckConstraint("fat_g >= 0", name=op.f("ck_food_item_fat_g")),
        sa.CheckConstraint("fibre_g >= 0", name=op.f("ck_food_item_fibre_g")),
        sa.CheckConstraint("kcal >= 0", name=op.f("ck_food_item_kcal")),
        sa.CheckConstraint("protein_g >= 0", name=op.f("ck_food_item_protein_g")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_food_item")),
        sa.UniqueConstraint("source", "source_id", name=op.f("uq_food_item_source")),
    )
    op.create_table(
        "food_search",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("query", sa.String(), nullable=False),
        sa.Column("fetched_on", sa.Date(), nullable=False),
        sa.Column("food_ids", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_food_search")),
        sa.UniqueConstraint("source", "query", name=op.f("uq_food_search_source")),
    )


def downgrade() -> None:
    op.drop_table("food_search")
    op.drop_table("food_item")
