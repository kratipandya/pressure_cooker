"""Convert household measures to grams.

How much "1 cup" weighs depends on the food, so grams come from the food itself.
If it doesn't say, that's an error the app can ask about. We never guess.
"""

GRAMS = {"g": 1.0, "kg": 1000.0}

MILLILITRES = {
    "ml": 1.0,
    "l": 1000.0,
    "tsp": 5.0,
    "tbsp": 15.0,
    "katori": 150.0,
    "cup": 240.0,
    "bowl": 300.0,
}

ALIASES = {
    "gram": "g",
    "gm": "g",
    "kilo": "kg",
    "kilogram": "kg",
    "millilitre": "ml",
    "milliliter": "ml",
    "litre": "l",
    "liter": "l",
    "teaspoon": "tsp",
    "tl": "tsp",
    "tablespoon": "tbsp",
    "el": "tbsp",
    "pc": "piece",
    "pcs": "piece",
}


class UnitError(Exception):
    """We don't know how much this amount weighs."""


def normalise_unit(unit: str) -> str:
    """ "Slices" -> "slice", "Tbsp." -> "tbsp", "teaspoons" -> "tsp"."""
    unit = unit.strip().casefold().rstrip(".")
    if unit in ALIASES:
        return ALIASES[unit]
    if unit.endswith("s") and not unit.endswith("ss"):
        unit = unit[:-1]
    return ALIASES.get(unit, unit)


def to_grams(quantity: float, unit: str, unit_grams: dict[str, float]) -> float:
    """Weight of `quantity` × `unit`.

    `unit_grams` is what one unit of this food weighs, e.g. {"slice": 40, "cup": 200}.
    One known volume is enough to work out the others: if a cup is 240 g, a tbsp is 15 g.
    """
    unit = normalise_unit(unit)
    if unit in GRAMS:
        return quantity * GRAMS[unit]
    if unit in unit_grams:
        return quantity * unit_grams[unit]
    if unit in MILLILITRES:
        # Work from the largest known measure: small ones are less precise.
        known = sorted((MILLILITRES[u], u) for u in unit_grams if u in MILLILITRES)
        if known:
            millilitres, name = known[-1]
            return quantity * MILLILITRES[unit] * unit_grams[name] / millilitres
    raise UnitError(f"Don't know how many grams are in 1 {unit} of this food")
