"""Fake websites and made-up foods, so tests never go online."""

import datetime as dt
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlmodel import Session, SQLModel

from pressure_cooker.db.models import Nutrition
from pressure_cooker.db.session import make_engine
from pressure_cooker.nutrition.foods import Food
from pressure_cooker.nutrition.lookup import KEEP_FOR, FoodMatches, OnlineSource, find_foods
from pressure_cooker.nutrition.sources import open_food_facts, usda

Json = dict[str, Any]
TODAY = dt.date(2030, 1, 1)


def fake_site(handler: Callable[[httpx.Request], Json | list[Json]]) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=handler(r))),
        base_url="http://site.test",
    )


# --- Open Food Facts


def product(**changes: Any) -> Json:
    nutriments = {"energy-kcal_100g": 60, "proteins_100g": 11, "fiber_100g": None}
    base = {"code": "123", "product_name": "Yoghurt", "nutriments": nutriments}
    return base | changes


def off_foods(*products: Json) -> list[Food]:
    return open_food_facts.search(fake_site(lambda _: {"hits": list(products)}), "yoghurt")


def test_off_reads_a_product() -> None:
    [food] = off_foods(product(product_name_de="Joghurt", brands=["xx:Marke", "xx:Other"]))
    assert (food.name, food.source, food.source_id) == ("Joghurt (Marke)", "off", "123")
    assert food.per_100g == Nutrition(kcal=60, protein_g=11)  # unknown fibre isn't zero
    assert food.unit_grams == {}


def test_off_converts_kilojoules() -> None:
    [food] = off_foods(product(nutriments={"energy-kj_100g": 418.4}))
    assert food.per_100g.kcal == 100


def test_off_drinks_can_be_measured_in_cups() -> None:
    [food] = off_foods(product(product_quantity_unit="ml"))
    assert food.grams(1, "cup") == 240


def test_off_skips_unusable_products() -> None:
    assert off_foods(
        product(nutriments={}),  # no calories
        product(product_name=" "),
        product(nutriments={"energy-kcal_100g": 5000}),  # impossible
        product(code="ok"),
    ) == off_foods(product(code="ok"))


def test_off_looks_beyond_germany_only_if_needed() -> None:
    queries = []

    def site(request: httpx.Request) -> Json:
        queries.append(request.url.params["q"])
        return {"hits": [] if "germany" in queries[-1] else [product()]}

    assert len(open_food_facts.search(fake_site(site), "yoghurt")) == 1
    assert queries == ['yoghurt countries:"en:germany"', "yoghurt"]


# --- USDA


def usda_foods(nutrients: dict[int, float], portions: list[Json]) -> list[Food]:
    def site(request: httpx.Request) -> Json | list[Json]:
        if request.url.path.endswith("/search"):
            found = [{"nutrientId": i, "value": value} for i, value in nutrients.items()]
            return {"foods": [{"fdcId": 7, "description": "Beans", "foodNutrients": found}]}
        return [{"fdcId": 7, "foodPortions": portions}]

    return usda.search(fake_site(site), "beans")


def test_usda_reads_a_food_and_takes_fibre_out_of_carbs() -> None:
    [food] = usda_foods({1008: 116, 1003: 9, 1005: 20.1, 1004: 0.4, 1079: 7.9}, [])
    assert (food.name, food.source, food.source_id) == ("Beans", "usda", "7")
    assert food.per_100g == Nutrition(kcal=116, protein_g=9, carbs_g=12.2, fat_g=0.4, fibre_g=7.9)


def test_usda_net_carbs_are_unknown_without_fibre() -> None:
    [food] = usda_foods({1008: 116, 1005: 20}, [])
    assert (food.per_100g.carbs_g, food.per_100g.fibre_g) == (None, None)


def test_usda_falls_back_to_newer_calorie_ids() -> None:
    [food] = usda_foods({2047: 360, 2048: 351}, [])
    assert food.per_100g.kcal == 360
    assert usda_foods({1003: 9}, []) == []  # no calories at all


def test_usda_portions() -> None:
    [food] = usda_foods(
        {1008: 100},
        [
            {"amount": 1, "modifier": "cup, mashed", "gramWeight": 250},
            {"amount": 2, "modifier": "cup", "gramWeight": 400},
            {"amount": 1, "modifier": "tablespoon", "gramWeight": 12.3},
            {"amount": 1, "measureUnit": {"name": "RACC"}, "gramWeight": 85},
        ],
    )
    assert food.unit_grams == {"cup": 200, "tbsp": 12.3}


# --- The whole lookup


class FakeSource:
    """Counts its calls and can be switched off."""

    def __init__(self, name: Any, *foods: str) -> None:
        self.foods = [
            Food(
                name=f, source=name, source_id=f, per_100g=Nutrition(kcal=1), unit_grams={"cup": 9}
            )
            for f in foods
        ]
        self.calls = 0
        self.down = False
        self.source = OnlineSource(name, self.search)

    def search(self, query: str) -> list[Food]:
        self.calls += 1
        if self.down:
            raise httpx.ConnectError("secret details")
        return self.foods


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def custom(name: str, kcal: float | None = 5) -> Food:
    return Food(name=name, source="custom", per_100g=Nutrition(kcal=kcal))


def names(matches: FoodMatches) -> list[str]:
    return [food.name for food in matches.foods]


def test_order_is_custom_then_off_then_usda(session: Session) -> None:
    off, us = FakeSource("off", "Rye toast"), FakeSource("usda", "Bread, rye")
    foods = [custom("My rye bread"), custom("Rye crackers", kcal=None)]
    matches = find_foods(session, foods, [off.source, us.source], "Rye")
    assert names(matches) == ["My rye bread", "Rye toast", "Bread, rye"]


def test_exact_custom_food_stays_offline(session: Session) -> None:
    off = FakeSource("off", "Other bread")
    foods = [custom("Bread"), custom("Rye bread")]
    assert names(find_foods(session, foods, [off.source], "bread")) == ["Bread"]
    assert off.calls == 0


def test_searches_are_saved_and_refreshed_later(session: Session) -> None:
    off = FakeSource("off", "B", "A")
    first = find_foods(session, [], [off.source], "Rye  Bread!", TODAY)
    again = find_foods(session, [], [off.source], "rye bread", TODAY + KEEP_FOR / 2)
    assert first == again
    assert names(again) == ["B", "A"]  # order kept
    assert off.calls == 1

    off.foods[0].per_100g.kcal = 2
    later = find_foods(session, [], [off.source], "rye bread", TODAY + KEEP_FOR)
    assert (off.calls, later.foods[0].per_100g.kcal) == (2, 2)


def test_nothing_found_is_not_saved(session: Session) -> None:
    off = FakeSource("off")
    find_foods(session, [], [off.source], "rye")
    find_foods(session, [], [off.source], "rye")
    assert off.calls == 2


def test_one_site_down(session: Session, caplog: pytest.LogCaptureFixture) -> None:
    off, us = FakeSource("off", "Rye"), FakeSource("usda", "Bread, rye")
    off.down = True
    matches = find_foods(session, [], [off.source, us.source], "rye")
    assert (names(matches), matches.unavailable) == (["Bread, rye"], ["off"])
    assert "secret" not in caplog.text


def test_old_results_are_used_when_a_site_is_down(session: Session) -> None:
    off = FakeSource("off", "Rye")
    find_foods(session, [], [off.source], "rye", TODAY)
    off.down = True
    matches = find_foods(session, [], [off.source], "rye", TODAY + KEEP_FOR * 2)
    assert (names(matches), matches.unavailable) == (["Rye"], [])


@pytest.mark.parametrize("answer", ["not json", json.dumps({"error": "changed"})])
def test_unexpected_answers_count_as_unavailable(session: Session, answer: str) -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text=answer)),
        base_url="http://site.test",
    )
    sources = [
        OnlineSource("off", lambda q: open_food_facts.search(client, q)),
        OnlineSource("usda", lambda q: usda.search(client, q)),
    ]
    assert find_foods(session, [], sources, "rye").unavailable == ["off", "usda"]


def test_symbols_only(session: Session) -> None:
    assert find_foods(session, [], [], "*:!") == FoodMatches(foods=[], unavailable=[])
