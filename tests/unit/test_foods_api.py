from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel

from pressure_cooker.api.main import app
from pressure_cooker.api.routers.foods import get_online_sources
from pressure_cooker.config import Settings, get_settings
from pressure_cooker.db.session import get_session, make_engine


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    foods = tmp_path / "foods.yaml"
    foods.write_text("- {name: Bread, per_100g: {kcal: 240}, household_units: {slice: 45}}")
    engine = make_engine(tmp_path / "test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        app.dependency_overrides = {
            get_settings: lambda: Settings(custom_foods_path=foods),
            get_session: lambda: session,
            get_online_sources: lambda: [],
        }
        yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()


def test_search(client: TestClient) -> None:
    body = client.get("/api/foods", params={"query": "bread"}).json()
    assert [food["name"] for food in body["foods"]] == ["Bread"]
    assert body["foods"][0]["per_100g"]["kcal"] == 240
    assert body["foods"][0]["unit_grams"] == {"slice": 45}


def test_empty_query_is_rejected(client: TestClient) -> None:
    assert client.get("/api/foods", params={"query": ""}).status_code == 422
