"""Rules for logging meals and working out a day's totals.

Kept apart from the API so the MCP server can use the same rules later.

A day's totals come from one of two places:
- recorded: the day has its own totals (all imported days do). They may not equal the sum
  of the meals, so when a meal changes, the recorded totals move by the same amount.
- meals: everything else. The totals are simply the sum of the day's meals.
"""

import datetime as dt
from collections import defaultdict
from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel
from sqlmodel import Session, col, select

from pressure_cooker.db.models import DailyLog, MealLog, Nutrition

NUTRIENTS = tuple(Nutrition.model_fields)


class DaySummary(BaseModel):
    date: dt.date
    closed: bool
    notes: str | None
    totals: Nutrition
    totals_from: Literal["recorded", "meals"]
    # Nutrients that some meals have no value for, so the real total is higher.
    incomplete: list[str]


class DayView(DaySummary):
    meals: list[MealLog]


def sum_meals(meals: Iterable[MealLog]) -> Nutrition:
    """Add up the known values. A nutrient nobody recorded stays None, not zero."""
    totals = Nutrition()
    for name in NUTRIENTS:
        known = [value for meal in meals if (value := getattr(meal, name)) is not None]
        setattr(totals, name, round(sum(known), 1) if known else None)
    return totals


def _summarise(date: dt.date, day: DailyLog | None, meals: list[MealLog]) -> DaySummary:
    recorded = day is not None and day.kcal is not None
    totals = (
        Nutrition(**{name: getattr(day, name) for name in NUTRIENTS})
        if recorded
        else sum_meals(meals)
    )
    return DaySummary(
        date=date,
        closed=day.closed if day else False,
        notes=day.raw_notes if day else None,
        totals=totals,
        totals_from="recorded" if recorded else "meals",
        incomplete=[]
        if recorded
        else [name for name in NUTRIENTS if any(getattr(meal, name) is None for meal in meals)],
    )


def _find_day(session: Session, date: dt.date) -> DailyLog | None:
    return session.exec(select(DailyLog).where(DailyLog.date == date)).one_or_none()


def get_day(session: Session, date: dt.date) -> DayView:
    """One day with its meals. A day with nothing logged comes back empty."""
    query = select(MealLog).where(MealLog.date == date).order_by(col(MealLog.id))
    meals = list(session.exec(query))
    summary = _summarise(date, _find_day(session, date), meals)
    return DayView(**dict(summary), meals=meals)


def list_days(session: Session, start: dt.date, end: dt.date) -> list[DaySummary]:
    """Every day in the range that has something logged, oldest first."""
    days = {
        day.date: day
        for day in session.exec(select(DailyLog).where(col(DailyLog.date).between(start, end)))
    }
    meals: dict[dt.date, list[MealLog]] = defaultdict(list)
    for meal in session.exec(select(MealLog).where(col(MealLog.date).between(start, end))):
        meals[meal.date].append(meal)
    return [_summarise(date, days.get(date), meals[date]) for date in sorted({*days, *meals})]


def edit_day(session: Session, date: dt.date) -> DailyLog:
    """Get the day's row to change it, creating it if needed.

    Clearing source_file marks the day as edited here, so `make import` leaves it alone.
    """
    day = _find_day(session, date) or DailyLog(date=date)
    day.source_file = None
    session.add(day)
    session.flush()
    return day


def change_meal(session: Session, before: MealLog | None, after: MealLog | None) -> None:
    """Add (no before), edit (both) or delete (no after) a meal, keeping totals in step.

    `after` is a new, unsaved row. When editing, its values are copied onto `before`.
    """
    # Look the days up first, so nothing half-changed gets written along the way.
    days = {meal.date: edit_day(session, meal.date) for meal in (before, after) if meal}

    for date, day in days.items():
        if day.kcal is None:
            continue  # no recorded totals: they are summed when read
        for name in NUTRIENTS:
            if (recorded := getattr(day, name)) is None:
                continue
            removed = getattr(before, name) or 0 if before and before.date == date else 0
            added = getattr(after, name) or 0 if after and after.date == date else 0
            setattr(day, name, max(0, round(recorded - removed + added, 1)))

    if before is None:
        session.add(after)
    elif after is None:
        session.delete(before)
    else:
        for name, value in after.model_dump(exclude={"id"}).items():
            setattr(before, name, value)
    session.flush()
