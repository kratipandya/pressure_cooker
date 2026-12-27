"""Work out the nutrition of a list of ingredients."""

from collections.abc import Iterable

from pydantic import BaseModel, Field

from pressure_cooker.db.models import Nutrition
from pressure_cooker.nutrition.foods import Food

NUTRIENTS = tuple(Nutrition.model_fields)


class Ingredient(BaseModel):
    """An amount of a food, e.g. 2 slices of bread."""

    food: Food
    quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str


class NutritionTotal(BaseModel):
    """A sum of the known values, and which nutrients are missing some."""

    totals: Nutrition
    # Nutrients that at least one part has no value for, so the real total may be higher.
    incomplete: list[str]


def scale(per_100g: Nutrition, grams: float) -> Nutrition:
    """Nutrition of `grams` of a food, given its values per 100 g. Unknown stays unknown."""
    scaled = Nutrition()
    for name in NUTRIENTS:
        value = getattr(per_100g, name)
        if value is not None:  # not `if value`: that would also skip a real 0
            setattr(scaled, name, value * grams / 100)
    return scaled


def add_up(parts: Iterable[Nutrition]) -> NutritionTotal:
    """Add the known values. A nutrient that no part has a value for stays None, not zero."""
    parts = list(parts)
    totals = Nutrition()
    incomplete = []
    for name in NUTRIENTS:
        values = [getattr(part, name) for part in parts]
        known = [value for value in values if value is not None]
        if known:
            setattr(totals, name, sum(known))
        if len(known) < len(values):
            incomplete.append(name)
    return NutritionTotal(totals=totals, incomplete=incomplete)


def calculate(ingredients: Iterable[Ingredient]) -> NutritionTotal:
    """Total nutrition of all the ingredients together, not rounded.

    Raises UnitError if an ingredient's weight can't be known, so the app can ask.
    """
    return add_up(
        scale(item.food.per_100g, item.food.grams(item.quantity, item.unit)) for item in ingredients
    )
