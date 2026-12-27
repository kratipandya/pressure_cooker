import datetime as dt
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, select

from pressure_cooker.config import PROJECT_ROOT
from pressure_cooker.db.models import DailyLog, MealLog, WeightEntry
from pressure_cooker.db.session import make_engine

DAY = dt.date(2030, 1, 1)


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = make_engine(tmp_path / "db" / "test.db")
    yield engine
    engine.dispose()


@pytest.fixture
def alembic_config(engine: Engine) -> Config:
    config = Config(toml_file=PROJECT_ROOT / "pyproject.toml")
    config.attributes["engine"] = engine
    return config


@pytest.fixture
def session(engine: Engine, alembic_config: Config) -> Iterator[Session]:
    command.upgrade(alembic_config, "head")
    with Session(engine) as session:
        yield session


def test_migrations_match_the_models(alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)  # raises if a model changed without a migration


def test_migrations_can_be_undone(engine: Engine, alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]


def test_unrecorded_nutrition_stays_empty(session: Session) -> None:
    session.add(DailyLog(date=DAY, kcal=1800, protein_g=70.5, fibre_g=0))
    session.commit()
    session.expire_all()

    day = session.exec(select(DailyLog)).one()
    assert (day.date, day.kcal, day.protein_g, day.fibre_g) == (DAY, 1800, 70.5, 0)
    assert day.carbs_g is None
    assert day.fat_g is None


def test_a_day_can_have_several_snacks(session: Session) -> None:
    session.add(MealLog(date=DAY, meal_type="snack", raw_text="an apple"))
    session.add(MealLog(date=DAY, meal_type="snack", raw_text="a pear"))
    session.commit()
    assert len(session.exec(select(MealLog)).all()) == 2


@pytest.mark.parametrize(
    "rows",
    [
        [DailyLog(date=DAY), DailyLog(date=DAY)],
        [WeightEntry(date=DAY, kg=70), WeightEntry(date=DAY, kg=71)],
        [WeightEntry(date=DAY, kg=0)],
        [DailyLog(date=DAY, kcal=-1)],
        [MealLog(date=DAY, meal_type="lunch", raw_text="soup", fat_g=-1)],
    ],
    ids=["same day twice", "two weights a day", "zero weight", "negative kcal", "negative fat"],
)
def test_database_rejects_bad_rows(session: Session, rows: list[SQLModel]) -> None:
    session.add_all(rows)
    with pytest.raises(IntegrityError):
        session.commit()
