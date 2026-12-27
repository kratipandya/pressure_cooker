"""Daily targets, worked out from the profile and logged weights.

Nothing is stored. Targets are recalculated from the weigh-ins each time, so correcting or
deleting a weight also corrects the targets. These are estimates, not medical advice.
"""

import datetime as dt
from collections.abc import Iterable

from pydantic import BaseModel

from pressure_cooker.db.models import WeightEntry
from pressure_cooker.profile import Person, Profile

KCAL_PER_KG = 7700  # rough energy in 1 kg of body weight
MAX_WEEKLY_LOSS_SHARE = 0.0075  # never plan to lose more than 0.75% of body weight a week

# Daily energy = energy at rest × activity
ACTIVITY = {
    "sedentary": 1.2,
    "sedentary_light": 1.375,
    "light": 1.375,
    "moderate": 1.55,
    "active": 1.725,
}


class TargetRange(BaseModel):
    target: float
    low: float
    high: float


class Targets(BaseModel):
    based_on_kg: float
    maintenance_kcal: float  # estimated energy to stay at this weight
    weekly_loss_kg: float  # the pace these targets lead to
    kcal: TargetRange
    protein_g: TargetRange
    carbs_g: TargetRange
    fat_g: TargetRange
    fibre_g: TargetRange


def reference_weight(start_kg: float, weights: Iterable[WeightEntry], step_kg: float) -> float:
    """The weight targets are based on. It only moves after a change of at least `step_kg`.

    Small day-to-day changes are mostly water, so they shouldn't move the targets.
    """
    reference = start_kg
    for entry in sorted(weights, key=lambda entry: entry.date):
        if abs(entry.kg - reference) >= step_kg - 1e-9:  # floats: 70.1 - 68.1 is just under 2
            reference = entry.kg
    return reference


def maintenance_kcal(person: Person, kg: float, year: int) -> float:
    """Mifflin-St Jeor formula: energy at rest, times activity."""
    age = year - person.birth_year
    sex = -161 if person.sex == "female" else 5
    at_rest = 10 * kg + 6.25 * person.height_cm - 5 * age + sex
    return at_rest * ACTIVITY[person.activity_level]


def planned_weekly_loss(profile: Profile, kg: float) -> float:
    """The chosen pace, within both safety limits. Zero once the goal is reached."""
    if kg <= profile.person.long_term_goal_kg[1]:
        return 0
    return min(
        profile.targets.weekly_loss_kg,
        profile.safety.max_weekly_loss_kg,
        MAX_WEEKLY_LOSS_SHARE * kg,
    )


def _middle(limits: tuple[float, float]) -> TargetRange:
    low, high = limits
    return TargetRange(target=(low + high) / 2, low=low, high=high)


def _around(target: float, limits: tuple[float, float], floor: float) -> TargetRange:
    """A range as wide as the one in the profile, but centred on `target`."""
    half = (limits[1] - limits[0]) / 2
    return TargetRange(target=target, low=max(floor, target - half), high=target + half)


def calculate_targets(profile: Profile, weights: Iterable[WeightEntry], date: dt.date) -> Targets:
    """Targets for `date`, using only the weights logged up to then.

    Protein, fat and fibre come straight from the profile. Calories follow the weight, and
    carbs get the calories that are left over.
    """
    settings = profile.targets
    known = [entry for entry in weights if entry.date <= date]
    kg = reference_weight(profile.person.weight_kg, known, settings.recalc_every_kg)

    maintenance = maintenance_kcal(profile.person, kg, date.year)
    planned = maintenance - planned_weekly_loss(profile, kg) * KCAL_PER_KG / 7
    # Round first, so rounding can't go below the minimum.
    kcal = max(profile.safety.min_kcal, round(planned, -1))

    protein, fat, fibre = map(_middle, (settings.protein_g, settings.fat_g, settings.fibre_g))
    left_over = kcal - 4 * protein.target - 9 * fat.target - 2 * fibre.target
    carbs = max(0, round(left_over / 4))

    return Targets(
        based_on_kg=kg,
        maintenance_kcal=round(maintenance, -1),
        weekly_loss_kg=round(max(0, maintenance - kcal) * 7 / KCAL_PER_KG, 2),
        kcal=_around(kcal, settings.kcal, floor=profile.safety.min_kcal),
        protein_g=protein,
        carbs_g=_around(carbs, settings.carbs_g, floor=0),
        fat_g=fat,
        fibre_g=fibre,
    )
