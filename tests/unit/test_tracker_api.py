import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel

from pressure_cooker.api.main import app
from pressure_cooker.db.models import DailyLog, MealLog
from pressure_cooker.db.session import get_session, make_engine
from pressure_cooker.ingestion.tracker_import import TrackerData, save

Json = dict[str, Any]
DAY, NEXT_DAY = "2030-01-01", "2030-01-02"
SOUP: Json = {"date": DAY, "meal_type": "lunch", "raw_text": "soup", "kcal": 300, "protein_g": 10.1}
APPLE: Json = {"date": DAY, "meal_type": "snack", "raw_text": "apple", "kcal": 80}


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(session: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


def ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json()


def imported_day() -> TrackerData:
    """A day whose recorded total (1000) is more than its one meal (300)."""
    date = dt.date.fromisoformat(DAY)
    return TrackerData(
        days=[DailyLog(date=date, kcal=1000, protein_g=50, closed=True, source_file="a.xlsx")],
        meals=[
            MealLog(date=date, meal_type="lunch", raw_text="old", kcal=300, source_file="a.xlsx")
        ],
    )


@pytest.fixture
def imported_meal_id(session: Session, client: TestClient) -> int:
    save(session, imported_day())
    session.commit()
    meal_id: int = client.get(f"/api/days/{DAY}").json()["meals"][0]["id"]
    return meal_id


def test_running_total_follows_the_meals(client: TestClient) -> None:
    ok(client.post("/api/meals", json=SOUP), 201)
    day = ok(client.post("/api/meals", json=APPLE), 201)
    assert (day["totals"]["kcal"], day["totals_from"], day["closed"]) == (380, "meals", False)

    soup_id, apple_id = (meal["id"] for meal in day["meals"])
    day = ok(client.put(f"/api/meals/{soup_id}", json=SOUP | {"kcal": 350}))
    assert day["totals"]["kcal"] == 430
    day = ok(client.delete(f"/api/meals/{apple_id}"))
    assert day["totals"]["kcal"] == 350


def test_unknown_values_are_flagged_not_counted_as_zero(client: TestClient) -> None:
    client.post("/api/meals", json=SOUP)
    day = ok(client.post("/api/meals", json=APPLE), 201)
    assert (day["totals"]["protein_g"], day["totals"]["fat_g"]) == (10.1, None)
    assert day["incomplete"] == ["protein_g", "carbs_g", "fat_g", "fibre_g"]


def test_empty_day_has_no_totals(client: TestClient) -> None:
    day = ok(client.get(f"/api/days/{DAY}"))
    assert (day["meals"], day["totals"]["kcal"]) == ([], None)
    assert ok(client.get("/api/days")) == []


def test_moving_a_meal_to_another_day(client: TestClient) -> None:
    meal_id = client.post("/api/meals", json=SOUP).json()["meals"][0]["id"]
    ok(client.put(f"/api/meals/{meal_id}", json=SOUP | {"date": NEXT_DAY}))
    assert ok(client.get(f"/api/days/{DAY}"))["meals"] == []
    assert ok(client.get(f"/api/days/{NEXT_DAY}"))["totals"]["kcal"] == 300


def test_editing_an_imported_day_moves_its_recorded_total(
    client: TestClient, imported_meal_id: int
) -> None:
    url = f"/api/meals/{imported_meal_id}"
    day = ok(client.put(url, json=SOUP | {"kcal": 350, "protein_g": None}))
    assert (day["totals"]["kcal"], day["totals_from"]) == (1050, "recorded")
    day = ok(client.post("/api/meals", json=APPLE | {"protein_g": 1, "fat_g": 2}), 201)
    assert (day["totals"]["kcal"], day["totals"]["protein_g"]) == (1130, 51)
    assert day["totals"]["fat_g"] is None  # the rest of the day's fat was never recorded
    assert ok(client.delete(url))["totals"]["kcal"] == 780


def test_recorded_totals_never_go_below_zero(client: TestClient, imported_meal_id: int) -> None:
    ok(client.put(f"/api/days/{DAY}/totals", json={"kcal": 100}))
    assert ok(client.delete(f"/api/meals/{imported_meal_id}"))["totals"]["kcal"] == 0


def test_totals_can_be_set_and_cleared(client: TestClient, imported_meal_id: int) -> None:
    day = ok(client.put(f"/api/days/{DAY}/totals", json={"kcal": 1200}))
    assert (day["totals"]["kcal"], day["totals"]["protein_g"]) == (1200, None)
    day = ok(client.delete(f"/api/days/{DAY}/totals"))
    assert (day["totals"]["kcal"], day["totals_from"]) == (300, "meals")


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("DELETE", "/meals/{id}", None),
        ("PUT", "/meals/{id}", SOUP),
        ("POST", "/meals", APPLE),
        ("PUT", f"/days/{DAY}/totals", {"kcal": 1200}),
        ("PUT", f"/days/{DAY}/notes", {"notes": "edited"}),
        ("POST", f"/days/{DAY}/reopen", None),
    ],
)
def test_import_keeps_every_kind_of_edit(
    session: Session,
    client: TestClient,
    imported_meal_id: int,
    method: str,
    path: str,
    body: Json | None,
) -> None:
    response = client.request(method, "/api" + path.format(id=imported_meal_id), json=body)
    assert response.is_success, response.text
    edited = client.get(f"/api/days/{DAY}").json()

    save(session, imported_day())
    session.commit()
    assert client.get(f"/api/days/{DAY}").json() == edited


def test_close_and_reopen(client: TestClient) -> None:
    assert ok(client.post(f"/api/days/{DAY}/close"))["closed"] is True
    ok(client.post("/api/meals", json=SOUP), 201)  # a forgotten meal can still be added
    assert ok(client.get(f"/api/days/{DAY}"))["closed"] is True
    assert ok(client.post(f"/api/days/{DAY}/reopen"))["closed"] is False


def test_list_days_in_a_range(client: TestClient) -> None:
    client.post("/api/meals", json=SOUP)
    client.post("/api/meals", json=APPLE | {"date": NEXT_DAY})
    kcal = {day["date"]: day["totals"]["kcal"] for day in ok(client.get("/api/days"))}
    assert kcal == {DAY: 300, NEXT_DAY: 80}
    days = ok(client.get("/api/days", params={"start": NEXT_DAY}))
    assert [day["date"] for day in days] == [NEXT_DAY]


def test_weight_add_correct_delete(client: TestClient) -> None:
    ok(client.put(f"/api/weights/{NEXT_DAY}", json={"kg": 70.2}))
    ok(client.put(f"/api/weights/{DAY}", json={"kg": 7}), 422)
    ok(client.put(f"/api/weights/{DAY}", json={"kg": 71}))
    ok(client.put(f"/api/weights/{DAY}", json={"kg": 70.5}))
    weights = [(entry["date"], entry["kg"]) for entry in ok(client.get("/api/weights"))]
    assert weights == [(DAY, 70.5), (NEXT_DAY, 70.2)]

    assert client.delete(f"/api/weights/{DAY}").status_code == 204
    assert client.delete(f"/api/weights/{DAY}").status_code == 404


@pytest.mark.parametrize(
    "change",
    [{"kcal": -1}, {"kcal": None}, {"meal_type": "lunhc"}, {"raw_text": "  "}, {"date": "today"}],
)
def test_bad_meals_are_rejected(client: TestClient, change: Json) -> None:
    ok(client.post("/api/meals", json=SOUP | change), 422)
    assert ok(client.get("/api/days")) == []


def test_missing_meal_is_404(client: TestClient) -> None:
    ok(client.put("/api/meals/99", json=SOUP), 404)
    ok(client.delete("/api/meals/99"), 404)
