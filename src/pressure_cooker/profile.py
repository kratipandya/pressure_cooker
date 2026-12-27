"""The person using the app, from data/profile/profile.yaml (private).

Only the parts used so far are read. Other sections are ignored until a feature needs them.
"""

from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import AfterValidator, BaseModel, Field, ValidationError


class ProfileError(Exception):
    """profile.yaml is missing or has a mistake."""


def _low_to_high(value: tuple[float, float]) -> tuple[float, float]:
    if value[0] > value[1]:
        raise ValueError("write ranges as [low, high]")
    return value


Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Range = Annotated[tuple[Positive, Positive], AfterValidator(_low_to_high)]


class Person(BaseModel):
    sex: Literal["female", "male"]
    birth_year: int = Field(ge=1900, le=2100)
    height_cm: float = Field(ge=100, le=250)
    weight_kg: float = Field(ge=20, le=400)
    activity_level: Literal["sedentary", "sedentary_light", "light", "moderate", "active"]
    long_term_goal_kg: Range


class TargetSettings(BaseModel):
    kcal: Range
    protein_g: Range
    carbs_g: Range
    fat_g: Range
    fibre_g: Range
    recalc_every_kg: Positive = 2
    weekly_loss_kg: float = Field(default=0.5, ge=0, allow_inf_nan=False)


class Safety(BaseModel):
    min_kcal: float = Field(default=1200, ge=1000, allow_inf_nan=False)
    max_weekly_loss_kg: float = Field(default=0.75, ge=0, allow_inf_nan=False)


class Profile(BaseModel):
    person: Person
    targets: TargetSettings
    safety: Safety = Safety()


def load_profile(path: Path) -> Profile:
    try:
        return Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except FileNotFoundError as error:
        raise ProfileError(f"{path.name} is missing. Run 'make setup' to create it.") from error
    except yaml.YAMLError as error:
        raise ProfileError(f"{path.name} isn't valid YAML") from error
    except ValidationError as error:
        # Say where the mistakes are, without repeating the private values.
        places = ", ".join(".".join(map(str, e["loc"])) + f" ({e['msg']})" for e in error.errors())
        raise ProfileError(f"{path.name} has a mistake in: {places}") from error
