"""USDA FoodData Central: generic foods like "lentils, cooked". Needs a free key."""

import re

import httpx
from pydantic import BaseModel, ValidationError

from pressure_cooker.db.models import Nutrition
from pressure_cooker.nutrition.foods import Food
from pressure_cooker.nutrition.units import normalise_unit

URL = "https://api.nal.usda.gov"

# USDA nutrient ids, best first. Newer foods use different ids for the same thing.
KCAL = (1008, 2047, 2048)
PROTEIN = (1003,)
CARBS = (1005,)
FAT = (1004, 1085)
FIBRE = (1079, 2033)


class _Nutrient(BaseModel):
    nutrientId: int
    value: float | None = None


class _SearchHit(BaseModel):
    fdcId: int
    description: str
    foodNutrients: list[_Nutrient]


class _MeasureUnit(BaseModel):
    name: str = ""


class _Portion(BaseModel):
    amount: float | None = None
    modifier: str | None = None
    measureUnit: _MeasureUnit = _MeasureUnit()
    gramWeight: float


class _Details(BaseModel):
    fdcId: int
    foodPortions: list[_Portion] = []


def _nutrition(nutrients: list[_Nutrient]) -> Nutrition:
    values = {n.nutrientId: n.value for n in nutrients if n.value is not None}

    def first(ids: tuple[int, ...]) -> float | None:
        return next((values[i] for i in ids if i in values), None)

    carbs, fibre = first(CARBS), first(FIBRE)
    # USDA counts fibre as carbs; European labels don't. Follow the labels.
    net_carbs = None if carbs is None or fibre is None else max(0, round(carbs - fibre, 2))
    return Nutrition(
        kcal=first(KCAL),
        protein_g=first(PROTEIN),
        carbs_g=net_carbs,
        fat_g=first(FAT),
        fibre_g=fibre,
    )


def _unit_grams(portions: list[_Portion]) -> dict[str, float]:
    """{"cup": 198, "tbsp": 12.3}. A plain "cup" wins over "cup, chopped"."""
    plain: dict[str, float] = {}
    qualified: dict[str, float] = {}
    for portion in portions:
        text = portion.modifier or portion.measureUnit.name
        unit = re.split(r"[,(]", text)[0]
        if not portion.amount or portion.gramWeight <= 0 or not unit.strip():
            continue
        if unit in ("undetermined", "RACC"):
            continue
        target = plain if unit == text else qualified
        target.setdefault(normalise_unit(unit), portion.gramWeight / portion.amount)
    return qualified | plain


def search(client: httpx.Client, query: str, limit: int = 10) -> list[Food]:
    response = client.get(
        "/fdc/v1/foods/search",
        params={
            "query": query,
            "dataType": "Foundation,SR Legacy",  # generic foods, not US supermarket brands
            "requireAllWords": True,
            "pageSize": limit,
        },
    )
    response.raise_for_status()
    hits = [_SearchHit.model_validate(hit) for hit in response.json()["foods"]]
    if not hits:
        return []

    ids = ",".join(str(hit.fdcId) for hit in hits)
    response = client.get("/fdc/v1/foods", params={"fdcIds": ids})
    response.raise_for_status()
    details = [_Details.model_validate(item) for item in response.json()]
    portions = {item.fdcId: item.foodPortions for item in details}

    foods = []
    for hit in hits:
        per_100g = _nutrition(hit.foodNutrients)
        if per_100g.kcal is None:
            continue
        try:
            food = Food(
                name=hit.description,
                source="usda",
                source_id=str(hit.fdcId),
                per_100g=per_100g,
                unit_grams=_unit_grams(portions.get(hit.fdcId, [])),
            )
        except ValidationError:
            continue
        foods.append(food)
    return foods
