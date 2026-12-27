"""The person here is made up."""

import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel

from pressure_cooker.api.main import app
from pressure_cooker.config import PROJECT_ROOT, Settings, get_settings
from pressure_cooker.db.models import WeightEntry
from pressure_cooker.db.session import get_session, make_engine
from pressure_cooker.nutrition.targets import (
    TargetRange,
    Targets,
    calculate_targets,
    maintenance_kcal,
    planned_weekly_loss,
    reference_weight,
)
from pressure_cooker.profile import Profile, ProfileError, load_profile

EXAMPLE = PROJECT_ROOT / "config" / "profile.example.yaml"
DAY = dt.date(2030, 3, 1)


def profile(**changes: dict[str, Any]) -> Profile:
    """Changes are per section: profile(person={"weight_kg": 90})."""
    base: dict[str, dict[str, Any]] = {
        "person": {
            "sex": "female",
            "birth_year": 1990,
            "height_cm": 180,
            "weight_kg": 100,
            "activity_level": "light",
            "long_term_goal_kg": [70, 75],
        },
        "targets": {
            "kcal": [1900, 2000],
            "protein_g": [100, 120],
            "carbs_g": [180, 200],
            "fat_g": [60, 70],
            "fibre_g": [25, 35],
        },
        "safety": {"min_kcal": 1400},
    }
    for section, values in changes.items():
        base[section] |= values
    return Profile.model_validate(base)


def weights(*kilos: float) -> list[WeightEntry]:
    """One weigh-in a day, starting on 1 January."""
    start = dt.date(2030, 1, 1)
    return [WeightEntry(date=start + dt.timedelta(days=i), kg=kg) for i, kg in enumerate(kilos)]


def targets(*kilos: float, **changes: dict[str, Any]) -> Targets:
    return calculate_targets(profile(**changes), weights(*kilos), DAY)


def test_maintenance_by_hand() -> None:
    # 10×100 + 6.25×180 - 5×40 - 161 = 1764 at rest, × 1.375
    assert maintenance_kcal(profile().person, 100, 2030) == pytest.approx(2425.5)
    # Men: +5 instead of -161
    man = profile(person={"sex": "male", "activity_level": "sedentary"}).person
    assert maintenance_kcal(man, 100, 2030) == pytest.approx(1930 * 1.2)


def test_targets_by_hand() -> None:
    result = targets()
    # 2425.5 - 0.5 kg × 7700 / 7 = 1875.5
    assert result.kcal == TargetRange(target=1880, low=1830, high=1930)
    # Left over for carbs: (1880 - 110×4 - 65×9 - 30×2) / 4 = 198.75
    assert result.carbs_g == TargetRange(target=199, low=189, high=209)
    assert result.protein_g == TargetRange(target=110, low=100, high=120)
    assert (result.based_on_kg, result.weekly_loss_kg) == (100, 0.5)


@pytest.mark.parametrize(
    ("kilos", "expected"),
    [
        ([], 100),
        ([99, 98.5, 98.1], 100),  # less than 2 kg in total
        ([99, 98, 97], 98),  # moved at 98; 97 is only 1 kg further
        ([98, 96], 96),
        ([102], 102),  # works upwards too
        ([98, 99.9], 98),
    ],
)
def test_reference_weight_moves_in_steps(kilos: list[float], expected: float) -> None:
    assert reference_weight(100, weights(*kilos), step_kg=2) == expected


def test_reference_weight_with_awkward_decimals() -> None:
    assert reference_weight(70.1, weights(68.1), step_kg=2) == 68.1


def test_order_of_logging_does_not_matter() -> None:
    entries = weights(98, 97, 95.5)
    assert reference_weight(100, entries[::-1], 2) == reference_weight(100, entries, 2) == 95.5


def test_a_lower_weight_changes_only_calories_and_carbs() -> None:
    before, after = targets(), targets(98)
    assert after.kcal.target == before.kcal.target - 30  # 27.5, rounded to tens
    assert after.carbs_g.target < before.carbs_g.target
    assert (after.protein_g, after.fat_g, after.fibre_g) == (
        before.protein_g,
        before.fat_g,
        before.fibre_g,
    )


def test_past_days_ignore_later_weights() -> None:
    entries = weights(100, 90)
    assert calculate_targets(profile(), entries, dt.date(2030, 1, 1)).based_on_kg == 100
    assert calculate_targets(profile(), entries, dt.date(2030, 1, 2)).based_on_kg == 90


def test_pace_is_limited_by_the_stricter_rule() -> None:
    fast = {"weekly_loss_kg": 2}
    # 0.75% of 100 kg is 0.75 kg
    assert planned_weekly_loss(profile(targets=fast), 100) == pytest.approx(0.75)
    assert planned_weekly_loss(profile(targets=fast), 80) == pytest.approx(0.6)
    slow_limit = profile(targets=fast, safety={"max_weekly_loss_kg": 0.4})
    assert planned_weekly_loss(slow_limit, 100) == 0.4


@pytest.mark.parametrize("minimum", [1400, 1995, 2100])
def test_never_below_the_minimum(minimum: float) -> None:
    result = targets(safety={"min_kcal": minimum})
    assert result.kcal.target >= minimum
    assert result.kcal.low >= minimum


def test_minimum_slows_the_pace_it_reports() -> None:
    # 2425.5 - 2100 = 325.5 a day, × 7 / 7700
    assert targets(safety={"min_kcal": 2100}).weekly_loss_kg == 0.3


@pytest.mark.parametrize("kg", [75, 72, 60])
def test_at_the_goal_targets_keep_the_weight(kg: float) -> None:
    result = targets(kg)
    assert result.weekly_loss_kg == pytest.approx(0, abs=0.01)
    assert result.kcal.target == result.maintenance_kcal


def test_example_profile_is_valid() -> None:
    assert load_profile(EXAMPLE).targets.recalc_every_kg == 2


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("sex: female", "sex: unknown", "person.sex"),
        ("[80, 100]", "[100, 80]", r"targets.protein_g .*\[low, high\]"),
        ("min_kcal: 1200", "min_kcal: 500", "safety.min_kcal"),
        ("person:", "person: [", "isn't valid YAML"),
    ],
)
def test_profile_mistakes(tmp_path: Path, old: str, new: str, message: str) -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    assert old in text
    path = tmp_path / "profile.yaml"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ProfileError, match=message):
        load_profile(path)


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    app.dependency_overrides.clear()
    engine.dispose()


def client(session: Session, path: Path) -> TestClient:
    app.dependency_overrides[get_settings] = lambda: Settings(profile_path=path)
    app.dependency_overrides[get_session] = lambda: session
    return TestClient(app)


def test_api_uses_logged_weights(session: Session) -> None:
    session.add(WeightEntry(date=dt.date(2030, 1, 2), kg=72))
    api = client(session, EXAMPLE)
    assert api.get("/api/targets", params={"date": "2030-01-01"}).json()["based_on_kg"] == 75
    assert api.get("/api/targets", params={"date": "2030-01-02"}).json()["based_on_kg"] == 72


def test_api_explains_a_missing_profile(session: Session, tmp_path: Path) -> None:
    response = client(session, tmp_path / "profile.yaml").get("/api/targets")
    assert response.status_code == 503
    assert "make setup" in response.json()["detail"]
