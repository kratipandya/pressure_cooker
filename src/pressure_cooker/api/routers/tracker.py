"""Log meals and weight, and look at days."""

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlmodel import Session, col, select

from pressure_cooker import tracker
from pressure_cooker.db.models import MealLog, WeightEntry
from pressure_cooker.db.session import get_session
from pressure_cooker.nutrition.calculator import NUTRIENTS

router = APIRouter(tags=["tracker"])

SessionDep = Annotated[Session, Depends(get_session)]
Amount = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
MealType = Literal["breakfast", "lunch", "dinner", "snack", "dessert", "evening", "all day"]


class TotalsIn(BaseModel):
    """Leave a nutrient out if you don't know it. That's different from 0."""

    kcal: Amount
    protein_g: Amount | None = None
    carbs_g: Amount | None = None
    fat_g: Amount | None = None
    fibre_g: Amount | None = None


class MealIn(TotalsIn):
    date: dt.date
    eaten_at: dt.time | None = None
    meal_type: MealType
    raw_text: Text


class NotesIn(BaseModel):
    notes: str


class WeightIn(BaseModel):
    kg: Annotated[float, Field(ge=20, le=400)]


def find_meal(meal_id: int, session: SessionDep) -> MealLog:
    if (meal := session.get(MealLog, meal_id)) is None:
        raise HTTPException(404, "Meal not found")
    return meal


MealDep = Annotated[MealLog, Depends(find_meal)]


# --- Meals. Each change returns the updated day, so the running total is always at hand.


@router.post("/meals", status_code=201)
def add_meal(meal: MealIn, session: SessionDep) -> tracker.DayView:
    tracker.change_meal(session, before=None, after=MealLog(**meal.model_dump()))
    session.commit()
    return tracker.get_day(session, meal.date)


@router.put("/meals/{meal_id}")
def replace_meal(existing: MealDep, meal: MealIn, session: SessionDep) -> tracker.DayView:
    """Send the whole meal: anything left out is cleared."""
    tracker.change_meal(session, before=existing, after=MealLog(**meal.model_dump()))
    session.commit()
    return tracker.get_day(session, meal.date)


@router.delete("/meals/{meal_id}")
def delete_meal(existing: MealDep, session: SessionDep) -> tracker.DayView:
    date = existing.date
    tracker.change_meal(session, before=existing, after=None)
    session.commit()
    return tracker.get_day(session, date)


# --- Days


@router.get("/days")
def list_days(
    session: SessionDep, start: dt.date = dt.date.min, end: dt.date = dt.date.max
) -> list[tracker.DaySummary]:
    return tracker.list_days(session, start, end)


@router.get("/days/{date}")
def get_day(date: dt.date, session: SessionDep) -> tracker.DayView:
    return tracker.get_day(session, date)


@router.put("/days/{date}/totals")
def record_totals(date: dt.date, totals: TotalsIn, session: SessionDep) -> tracker.DayView:
    """Set the day's totals by hand. They're then used instead of the sum of the meals."""
    day = tracker.edit_day(session, date)
    for name, value in totals.model_dump().items():
        setattr(day, name, value)
    session.commit()
    return tracker.get_day(session, date)


@router.delete("/days/{date}/totals")
def clear_totals(date: dt.date, session: SessionDep) -> tracker.DayView:
    """Forget the recorded totals and use the sum of the meals."""
    day = tracker.edit_day(session, date)
    for name in NUTRIENTS:
        setattr(day, name, None)
    session.commit()
    return tracker.get_day(session, date)


@router.put("/days/{date}/notes")
def write_notes(date: dt.date, body: NotesIn, session: SessionDep) -> tracker.DayView:
    tracker.edit_day(session, date).raw_notes = body.notes.strip() or None
    session.commit()
    return tracker.get_day(session, date)


@router.post("/days/{date}/close")
def close_day(date: dt.date, session: SessionDep) -> tracker.DayView:
    """The last meal is logged. Meals can still be changed afterwards."""
    tracker.edit_day(session, date).closed = True
    session.commit()
    return tracker.get_day(session, date)


@router.post("/days/{date}/reopen")
def reopen_day(date: dt.date, session: SessionDep) -> tracker.DayView:
    tracker.edit_day(session, date).closed = False
    session.commit()
    return tracker.get_day(session, date)


# --- Weight. One entry per day, so the date identifies it.


def find_weight(session: Session, date: dt.date) -> WeightEntry | None:
    return session.exec(select(WeightEntry).where(WeightEntry.date == date)).one_or_none()


@router.get("/weights")
def list_weights(session: SessionDep) -> list[WeightEntry]:
    return list(session.exec(select(WeightEntry).order_by(col(WeightEntry.date))))


@router.put("/weights/{date}")
def record_weight(date: dt.date, body: WeightIn, session: SessionDep) -> WeightEntry:
    """Add the day's weight, or correct it."""
    entry = find_weight(session, date) or WeightEntry(date=date, kg=body.kg)
    entry.kg = body.kg
    session.add(entry)
    session.commit()
    session.refresh(entry)
    return entry


@router.delete("/weights/{date}", status_code=204)
def delete_weight(date: dt.date, session: SessionDep) -> None:
    if (entry := find_weight(session, date)) is None:
        raise HTTPException(404, "No weight logged that day")
    session.delete(entry)
    session.commit()
