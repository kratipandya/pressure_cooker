"""Open Food Facts: supermarket products, entered by volunteers. Needs no key."""

import httpx
from pydantic import BaseModel, Field, ValidationError

from pressure_cooker.db.models import Nutrition
from pressure_cooker.nutrition.foods import Food

URL = "https://search.openfoodfacts.org"
KJ_PER_KCAL = 4.184


class _Nutriments(BaseModel):
    kcal: float | None = Field(None, alias="energy-kcal_100g")
    kj: float | None = Field(None, alias="energy-kj_100g")
    protein_g: float | None = Field(None, alias="proteins_100g")
    carbs_g: float | None = Field(None, alias="carbohydrates_100g")
    fat_g: float | None = Field(None, alias="fat_100g")
    fibre_g: float | None = Field(None, alias="fiber_100g")


class _Product(BaseModel):
    code: str
    product_name: str | None = None
    product_name_de: str | None = None
    brands: list[str] | None = None
    product_quantity_unit: str | None = None
    nutriments: _Nutriments

    def to_food(self) -> Food | None:
        """None if there's no name or no calories, since we couldn't use it."""
        name = (self.product_name_de or self.product_name or "").strip()
        values = self.nutriments
        kcal = values.kcal
        if kcal is None and values.kj is not None:
            kcal = round(values.kj / KJ_PER_KCAL, 1)
        if not name or kcal is None:
            return None
        if self.brands:
            name = f"{name} ({self.brands[0].removeprefix('xx:')})"
        return Food(
            name=name,
            source="off",
            source_id=self.code,
            per_100g=Nutrition(
                kcal=kcal,
                protein_g=values.protein_g,
                carbs_g=values.carbs_g,
                fat_g=values.fat_g,
                fibre_g=values.fibre_g,
            ),
            # Drinks are labelled per 100 ml, so 1 ml counts as 1 g of those values.
            # Pack sizes aren't used: "1 serving" is often the whole pack.
            unit_grams={"ml": 1} if self.product_quantity_unit == "ml" else {},
        )


def _fetch(client: httpx.Client, query: str, limit: int) -> list[Food]:
    response = client.get("/search", params={"q": query, "page_size": limit, "langs": "de,en"})
    response.raise_for_status()
    foods = []
    for hit in response.json()["hits"]:
        try:
            food = _Product.model_validate(hit).to_food()
        except ValidationError:
            continue  # impossible or missing values: skip this product
        if food:
            foods.append(food)
    return foods


def search(client: httpx.Client, query: str, limit: int = 10) -> list[Food]:
    """Products sold in Germany, or from anywhere if there are none."""
    german = _fetch(client, f'{query} countries:"en:germany"', limit)
    return german or _fetch(client, query, limit)
