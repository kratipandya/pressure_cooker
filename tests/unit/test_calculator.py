"""All foods here are made up."""

import pytest

from pressure_cooker.db.models import Nutrition
from pressure_cooker.nutrition.calculator import Ingredient, calculate, scale
from pressure_cooker.nutrition.foods import Food
from pressure_cooker.nutrition.units import UnitError

BREAD = Food(
    name="Bread",
    source="custom",
    per_100g=Nutrition(kcal=250, protein_g=10, carbs_g=40, fat_g=4, fibre_g=8),
    unit_grams={"slice": 40},
)
POWDER = Food(
    name="Powder",
    source="custom",
    per_100g=Nutrition(kcal=400, protein_g=80, carbs_g=6, fat_g=2, fibre_g=0),
    unit_grams={"scoop": 30},
)


def assert_nutrition(actual: Nutrition, expected: Nutrition) -> None:
    # approx: computers store 0.1 + 0.2 as 0.30000000000000004
    assert actual.model_dump() == pytest.approx(expected.model_dump())


# --- scale()


def test_scale_100g_changes_nothing() -> None:
    assert_nutrition(scale(BREAD.per_100g, 100), BREAD.per_100g)


def test_scale_up_and_down() -> None:
    assert_nutrition(
        scale(BREAD.per_100g, 80),
        Nutrition(kcal=200, protein_g=8, carbs_g=32, fat_g=3.2, fibre_g=6.4),
    )
    assert_nutrition(
        scale(BREAD.per_100g, 250),
        Nutrition(kcal=625, protein_g=25, carbs_g=100, fat_g=10, fibre_g=20),
    )


def test_scale_keeps_unknown_and_zero_apart() -> None:
    result = scale(Nutrition(kcal=250, carbs_g=None, fibre_g=0), 50)
    assert result.kcal == pytest.approx(125)
    assert result.carbs_g is None  # unknown stays unknown
    assert result.fibre_g == 0  # a real zero stays zero


def test_scale_does_not_change_the_food() -> None:
    before = BREAD.per_100g.model_copy()
    scale(BREAD.per_100g, 80)
    assert BREAD.per_100g == before


# --- calculate()


def test_one_ingredient() -> None:
    result = calculate([Ingredient(food=BREAD, quantity=2, unit="slices")])
    assert_nutrition(
        result.totals, Nutrition(kcal=200, protein_g=8, carbs_g=32, fat_g=3.2, fibre_g=6.4)
    )


def test_ingredients_are_added_together() -> None:
    result = calculate(
        [
            Ingredient(food=BREAD, quantity=2, unit="slices"),
            Ingredient(food=POWDER, quantity=1, unit="scoop"),
        ]
    )
    assert_nutrition(
        result.totals, Nutrition(kcal=320, protein_g=32, carbs_g=33.8, fat_g=3.8, fibre_g=6.4)
    )


def test_the_same_food_can_appear_twice() -> None:
    slice_ = Ingredient(food=BREAD, quantity=1, unit="slice")
    grams = Ingredient(food=BREAD, quantity=60, unit="g")
    assert_nutrition(calculate([slice_, grams]).totals, BREAD.per_100g)


def test_unknown_weight_is_an_error() -> None:
    with pytest.raises(UnitError):
        calculate([Ingredient(food=BREAD, quantity=1, unit="cup")])


def test_missing_values_are_listed_and_the_rest_is_still_added() -> None:
    no_carbs = Food(
        name="Mystery powder",
        source="custom",
        per_100g=Nutrition(kcal=400, protein_g=80, fat_g=0, fibre_g=0),
    )
    result = calculate(
        [
            Ingredient(food=BREAD, quantity=100, unit="g"),
            Ingredient(food=no_carbs, quantity=50, unit="g"),
        ]
    )
    assert_nutrition(
        result.totals, Nutrition(kcal=450, protein_g=50, carbs_g=40, fat_g=4, fibre_g=8)
    )
    assert result.incomplete == ["carbs_g"]


def test_a_nutrient_nobody_knows_stays_unknown() -> None:
    water = Food(name="Water", source="custom", per_100g=Nutrition(kcal=0))
    result = calculate([Ingredient(food=water, quantity=1, unit="kg")])
    assert (result.totals.kcal, result.totals.fat_g) == (0, None)
    assert result.incomplete == ["protein_g", "carbs_g", "fat_g", "fibre_g"]


def test_no_ingredients() -> None:
    result = calculate([])
    assert (result.totals, result.incomplete) == (Nutrition(), [])
