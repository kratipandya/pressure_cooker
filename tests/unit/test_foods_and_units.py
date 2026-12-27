"""All foods here are made up."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from pressure_cooker.config import PROJECT_ROOT
from pressure_cooker.db.models import Nutrition
from pressure_cooker.nutrition.foods import Food
from pressure_cooker.nutrition.sources.custom_foods import (
    CustomFoodError,
    load_custom_foods,
    search,
)
from pressure_cooker.nutrition.units import UnitError, normalise_unit, to_grams


def food(name: str, values: dict[str, float] | None = None) -> Food:
    return Food(name=name, source="custom", per_100g=Nutrition(**(values or {})))


@pytest.mark.parametrize(
    ("written", "unit"),
    [
        ("Slices", "slice"),
        ("Tbsp.", "tbsp"),
        ("teaspoons", "tsp"),
        ("EL", "tbsp"),
        ("grams", "g"),
        ("glass", "glass"),
        ("katoris", "katori"),
    ],
)
def test_unit_spellings(written: str, unit: str) -> None:
    assert normalise_unit(written) == unit


@pytest.mark.parametrize(
    ("quantity", "unit", "unit_grams", "grams"),
    [
        (150, "g", {}, 150),
        (0.5, "kg", {}, 500),
        (2, "slices", {"slice": 40}, 80),
        (1.5, "cups", {"cup": 200}, 300),
        (2, "tbsp", {"cup": 120}, 15),  # worked out from the cup
        (100, "ml", {"cup": 240, "tsp": 9}, 100),  # the cup, not the less precise tsp
        (1, "tbsp", {"tbsp": 20, "cup": 240}, 20),  # a direct value wins
    ],
)
def test_to_grams(quantity: float, unit: str, unit_grams: dict[str, float], grams: float) -> None:
    assert to_grams(quantity, unit, unit_grams) == pytest.approx(grams)


@pytest.mark.parametrize(
    ("unit", "unit_grams"),
    [("cup", {}), ("cup", {"slice": 40}), ("slice", {"cup": 200}), ("handful", {"cup": 200})],
)
def test_unknown_weights_are_never_guessed(unit: str, unit_grams: dict[str, float]) -> None:
    with pytest.raises(UnitError, match=unit):
        to_grams(1, unit, unit_grams)


@pytest.mark.parametrize(
    "values", [{"kcal": 2560}, {"protein_g": -1}, {"protein_g": 60, "carbs_g": 50}]
)
def test_impossible_foods_are_rejected(values: dict[str, float]) -> None:
    with pytest.raises(ValidationError):
        food("typo", values)


def write(folder: Path, text: str) -> Path:
    path = folder / "foods.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loads_values_per_100g_and_per_serving(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        """
- {name: Bread, per_100g: {kcal: 240, fat_g: null}, household_units: {Slices: 45}}
- {name: Powder, per_serving: {grams: 30, kcal: 120, protein_g: 24}}
- {name: Only a name, per_100g: null}
""",
    )
    bread, powder, unknown = load_custom_foods(path)
    assert (bread.per_100g.kcal, bread.per_100g.fat_g) == (240, None)
    assert bread.grams(2, "slice") == 90
    assert (powder.per_100g.kcal, powder.per_100g.protein_g) == (400, 80)
    assert powder.per_100g.fibre_g is None
    assert unknown.per_100g == Nutrition()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("- {name: Bread, per_100g: {fiber_g: 5}}", r"food 1 \(Bread\)"),
        ("- {name: Bread, per_100g: {kcal: 2400}}", "kcal must be between"),
        ("- {name: Bread, per_100g: {kcal: 1}, per_serving: {grams: 9}}", "not both"),
        ("- {name: Bread, household_units: {slice: 0}}", r"food 1 \(Bread\)"),
        ("name: Bread", "should be a list"),
        ("- {name: Bread", "isn't valid YAML"),
        ("- Bread", "food 1"),
    ],
)
def test_file_mistakes_name_the_food(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(CustomFoodError, match=message):
        load_custom_foods(write(tmp_path, text))


def test_missing_file_means_no_custom_foods(tmp_path: Path) -> None:
    assert load_custom_foods(tmp_path / "nope.yaml") == []


def test_example_file_is_valid() -> None:
    assert load_custom_foods(PROJECT_ROOT / "config" / "custom_foods.example.yaml")


@pytest.mark.parametrize(
    ("query", "names"),
    [
        ("musli", ["Bio Müsli", "Choco Müsli (crunchy)"]),  # ambiguous: the caller asks
        ("müsli choco", ["Choco Müsli (crunchy)"]),
        ("bread", ["Bread"]),  # the exact name wins over "Rye bread"
        ("rye", ["Rye bread"]),
        ("bre", []),
        ("  ", []),
    ],
)
def test_search(query: str, names: list[str]) -> None:
    foods = [food(n) for n in ("Bio Müsli", "Choco Müsli (crunchy)", "Bread", "Rye bread")]
    assert [match.name for match in search(foods, query)] == names
