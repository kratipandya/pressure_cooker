"""What we know about a food, wherever it came from."""

from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, Field, model_validator

from pressure_cooker.db.models import Nutrition
from pressure_cooker.nutrition.units import normalise_unit, to_grams

PositiveGrams = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Unit = Annotated[str, AfterValidator(normalise_unit)]


class Food(BaseModel):
    name: str
    source: Literal["custom", "off", "usda"]
    source_id: str | None = None  # barcode or USDA id
    per_100g: Nutrition  # None = unknown, which is not zero
    unit_grams: dict[Unit, PositiveGrams] = {}  # {"slice": 40} = one slice weighs 40 g

    @model_validator(mode="after")
    def check_values_are_possible(self) -> Self:
        """Catch typos: 100 g of food can't hold more than 100 g of macros or ~900 kcal."""
        values = self.per_100g.model_dump()
        for name, value in values.items():
            limit = 902 if name == "kcal" else 100
            if value is not None and not 0 <= value <= limit:
                raise ValueError(f"{name} must be between 0 and {limit} per 100 g, got {value:g}")
        macros = sum(values[name] or 0 for name in ("protein_g", "carbs_g", "fat_g"))
        if macros > 101:  # labels are rounded
            raise ValueError(f"protein, carbs and fat add up to {macros:g} g per 100 g")
        return self

    def grams(self, quantity: float, unit: str) -> float:
        """Weight of an amount of this food. Raises UnitError if we can't know it."""
        return to_grams(quantity, unit, self.unit_grams)
