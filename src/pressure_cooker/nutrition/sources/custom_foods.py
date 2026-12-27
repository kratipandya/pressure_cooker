"""Your own foods, from data/profile/custom_foods.yaml. These win over online data."""

import unicodedata
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from pressure_cooker.db.models import Nutrition
from pressure_cooker.nutrition.foods import Food, PositiveGrams


class CustomFoodError(Exception):
    """A mistake in custom_foods.yaml."""


class _Values(Nutrition):
    model_config = {"extra": "forbid"}  # so a typo like "fiber_g" isn't ignored


class _Serving(_Values):
    grams: PositiveGrams


class _Entry(BaseModel):
    """One entry as written in the file: values per 100 g or per serving."""

    model_config = ConfigDict(extra="forbid")

    name: str
    per_100g: _Values | None = None
    per_serving: _Serving | None = None
    household_units: dict[str, float] = {}

    def to_food(self) -> Food:
        if self.per_100g and self.per_serving:
            raise ValueError("use per_100g or per_serving, not both")
        values = self.per_100g.model_dump() if self.per_100g else {}
        if self.per_serving:
            serving = self.per_serving.model_dump()
            scale = 100 / serving.pop("grams")
            values = {k: None if v is None else round(v * scale, 2) for k, v in serving.items()}
        return Food(
            name=self.name,
            source="custom",
            per_100g=Nutrition(**values),
            unit_grams=self.household_units,
        )


def load_custom_foods(path: Path) -> list[Food]:
    """Read the file. No file means no custom foods."""
    if not path.exists():
        return []
    try:
        entries = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    except yaml.YAMLError as error:
        raise CustomFoodError(f"{path.name} isn't valid YAML: {error}") from error
    if not isinstance(entries, list):
        raise CustomFoodError(f"{path.name} should be a list of foods")

    foods = []
    for number, entry in enumerate(entries, start=1):
        try:
            foods.append(_Entry.model_validate(entry).to_food())
        except (ValidationError, ValueError) as error:
            name = entry.get("name") if isinstance(entry, dict) else None
            raise CustomFoodError(f"{path.name}, food {number} ({name}): {error}") from error
    return foods


def _words(text: str) -> set[str]:
    """Lowercase words without accents: "Bio Müsli" -> {"bio", "musli"}."""
    plain = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return set("".join(c if c.isalnum() else " " for c in plain).split())


def search(foods: list[Food], query: str) -> list[Food]:
    """Foods whose name contains every word of the query. An exact name returns only itself.

    More than one result means the query is ambiguous, and the caller should ask.
    """
    wanted = _words(query)
    if not wanted:
        return []
    matches = [food for food in foods if wanted <= _words(food.name)]
    exact = [food for food in matches if wanted == _words(food.name)]
    return exact or matches
