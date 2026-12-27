"""Database tables. After changing one, create a migration (see docs/database.md)."""

import datetime as dt

from sqlalchemy import CheckConstraint
from sqlmodel import Field, SQLModel

# Predictable constraint names, so later migrations can refer to them.
SQLModel.metadata.naming_convention = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}


class Nutrition(SQLModel):
    """Columns shared by days and meals. None means "not recorded", which is not zero."""

    kcal: float | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    fibre_g: float | None = None


def _nutrition_not_negative() -> list[CheckConstraint]:
    return [CheckConstraint(f"{name} >= 0", name=name) for name in Nutrition.model_fields]


class DailyLog(Nutrition, table=True):
    """One day's totals as recorded. They may differ from the sum of that day's meals."""

    __tablename__ = "daily_log"
    __table_args__ = (*_nutrition_not_negative(),)

    id: int | None = Field(default=None, primary_key=True)
    date: dt.date = Field(unique=True)
    raw_notes: str | None = None
    source_file: str | None = None  # None = entered in the app


class MealLog(Nutrition, table=True):
    """One meal or snack. A day can have several with the same meal_type."""

    __tablename__ = "meal_log"
    __table_args__ = (*_nutrition_not_negative(),)

    id: int | None = Field(default=None, primary_key=True)
    date: dt.date = Field(index=True)
    eaten_at: dt.time | None = None  # imported meals have no time
    meal_type: str
    raw_text: str
    source_file: str | None = None  # None = entered in the app


class WeightEntry(SQLModel, table=True):
    """One weigh-in per day."""

    __tablename__ = "weight_entry"
    __table_args__ = (CheckConstraint("kg > 0", name="kg"),)

    id: int | None = Field(default=None, primary_key=True)
    date: dt.date = Field(unique=True)
    kg: float
