"""Daily targets."""

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from pressure_cooker.config import Settings, get_settings
from pressure_cooker.db.models import WeightEntry
from pressure_cooker.db.session import get_session
from pressure_cooker.nutrition.targets import Targets, calculate_targets
from pressure_cooker.profile import ProfileError, load_profile

router = APIRouter(tags=["targets"])


@router.get("/targets")
def get_targets(
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[Session, Depends(get_session)],
    date: dt.date | None = None,
) -> Targets:
    """Targets for a day (today if left out)."""
    try:
        profile = load_profile(settings.profile_path)
    except ProfileError as error:
        raise HTTPException(503, str(error)) from error
    weights = session.exec(select(WeightEntry)).all()
    return calculate_targets(profile, weights, date or dt.date.today())
