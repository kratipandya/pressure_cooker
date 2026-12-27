"""All spreadsheets here are made up."""

import datetime as dt
from collections.abc import Iterator
from pathlib import Path

import pytest
from openpyxl import Workbook
from sqlmodel import Session, SQLModel, select

from pressure_cooker.config import Settings
from pressure_cooker.db.models import DailyLog, MealLog
from pressure_cooker.db.session import make_engine
from pressure_cooker.ingestion import tracker_import
from pressure_cooker.ingestion.tracker_import import (
    MEAL_HEADERS,
    NUTRITION,
    ImportResult,
    TrackerError,
    read_all,
    save,
)

Cells = tuple[object, ...]

DAILY = ("Date", *NUTRITION, "Comments (Recipe / Food)")
JAN_1, JAN_2, JAN_3 = (dt.date(2030, 1, day) for day in (1, 2, 3))
DAY_1: Cells = ("1 Jan 2030", 1800, 70.5, 25, "LUNCH: soup")
DAY_3: Cells = ("3 Jan 2030", 1700, 60, 20, None)
FOOTER: list[Cells] = [
    ("AVERAGE", "=AVERAGE(B2:B3)", None, None, None),
    (None, None, None, None, None),
    ("TARGET RANGE", "1-2", "3-4", "5-6", None),
]
SOUP: Cells = ("1 Jan 2030", "Lunch", "soup", 300, 10, 5)
APPLE: Cells = ("1 Jan 2030", "Snack", "apple", 80, 0, 4)


def write(folder: Path, name: str, *sheets: list[Cells]) -> None:
    workbook = Workbook()
    workbook.remove(workbook.worksheets[0])
    for rows in sheets:
        sheet = workbook.create_sheet()
        for row in rows:
            sheet.append(row)
    workbook.save(folder / name)


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "db" / "test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def import_folder(session: Session, folder: Path) -> ImportResult:
    result = save(session, read_all(folder))
    session.commit()
    return result


def kcal_by_date(session: Session) -> dict[dt.date, float | None]:
    return {day.date: day.kcal for day in session.exec(select(DailyLog))}


def test_reads_days_and_meals(session: Session, tmp_path: Path) -> None:
    write(tmp_path, "a.xlsx", [DAILY, DAY_1, DAY_3, *FOOTER], [MEAL_HEADERS, SOUP, APPLE])
    assert import_folder(session, tmp_path) == ImportResult(2, 2, [])

    day_1, day_3 = session.exec(select(DailyLog).order_by("date")).all()
    assert (day_1.date, day_1.kcal, day_1.protein_g, day_1.fibre_g) == (JAN_1, 1800, 70.5, 25)
    assert (day_1.raw_notes, day_1.source_file) == ("LUNCH: soup", "a.xlsx")
    assert (day_1.carbs_g, day_1.fat_g) == (None, None)
    assert (day_3.date, day_3.raw_notes) == (JAN_3, None)  # the gap on 2 Jan stays a gap

    soup = session.exec(select(MealLog).where(MealLog.raw_text == "soup")).one()
    assert (soup.date, soup.meal_type, soup.kcal) == (JAN_1, "lunch", 300)


def test_reimport_replaces_old_values(session: Session, tmp_path: Path) -> None:
    write(tmp_path, "a.xlsx", [DAILY, DAY_1, DAY_3], [MEAL_HEADERS, SOUP, APPLE])
    import_folder(session, tmp_path)
    write(tmp_path, "a.xlsx", [DAILY, ("1 Jan 2030", 1500, 70, 25, None)], [MEAL_HEADERS, SOUP])
    import_folder(session, tmp_path)

    assert kcal_by_date(session) == {JAN_1: 1500}
    assert len(session.exec(select(MealLog)).all()) == 1


def test_days_logged_in_the_app_are_left_alone(session: Session, tmp_path: Path) -> None:
    write(tmp_path, "a.xlsx", [DAILY, DAY_1, DAY_3], [MEAL_HEADERS, SOUP, APPLE])
    import_folder(session, tmp_path)
    # In the app: correct one imported meal, and log a day the spreadsheet doesn't have.
    soup = session.exec(select(MealLog).where(MealLog.raw_text == "soup")).one()
    soup.kcal, soup.source_file = 350, None
    session.add(DailyLog(date=JAN_2, kcal=2000))
    session.commit()

    assert import_folder(session, tmp_path).skipped_dates == [JAN_1]
    assert kcal_by_date(session) == {JAN_1: 1800, JAN_2: 2000, JAN_3: 1700}
    meals = {meal.raw_text: meal.kcal for meal in session.exec(select(MealLog))}
    assert meals == {"soup": 350, "apple": 80}


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([DAILY, ("1 Jan 2030", "lots", 70, 25, None)], "row 2: Calories should be a number"),
        ([DAILY, ("1 Jan 2030", 1800, -5, 25, None)], "row 2: Protein should be a number"),
        ([DAILY, ("1 Jan 2030", 1800, 70, "=1+1", None)], "row 2: Fibre should be a number"),
        ([DAILY, DAY_1, ("2 Jann 2030", 1, 1, 1, None)], "row 3: can't read the date '2 Jann"),
        ([DAILY, (None, 1800, 70, 25, None)], "row 2: can't read the date"),
        ([DAILY, *FOOTER, DAY_1], "row 5: found a day below the end"),
        ([DAILY, DAY_1, DAY_1], "2030-01-01 is in b.xlsx and again in b.xlsx"),
        ([MEAL_HEADERS, ("1 Jan 2030", "Lunch", None, 1, 1, 1)], "row 2: Food is empty"),
        ([("Date", "Steps"), ("1 Jan 2030", 9000)], "unknown columns"),
    ],
)
def test_mistakes_are_reported_with_their_location(
    tmp_path: Path, rows: list[Cells], message: str
) -> None:
    write(tmp_path, "b.xlsx", rows)
    with pytest.raises(TrackerError, match=message):
        read_all(tmp_path)


def test_same_day_in_two_files_is_an_error(tmp_path: Path) -> None:
    write(tmp_path, "a.xlsx", [DAILY, DAY_1])
    write(tmp_path, "b.xlsx", [DAILY, DAY_1])
    with pytest.raises(TrackerError, match="is in a.xlsx and again in b.xlsx"):
        read_all(tmp_path)


def test_excel_lock_files_are_ignored(tmp_path: Path) -> None:
    (tmp_path / "~$a.xlsx").write_text("lock")
    with pytest.raises(TrackerError, match=r"No \.xlsx files"):
        read_all(tmp_path)


def test_command_prints_a_summary(
    session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(tracker_import, "get_settings", lambda: Settings(tracker_dir=tmp_path))
    monkeypatch.setattr(tracker_import, "get_engine", session.get_bind)
    write(tmp_path, "a.xlsx", [DAILY, DAY_1, DAY_3], [MEAL_HEADERS, SOUP])
    session.add(DailyLog(date=JAN_3, kcal=2000))
    session.commit()

    tracker_import.main()
    assert capsys.readouterr().out.splitlines() == [
        "a.xlsx: 2 days (2030-01-01 to 2030-01-03), 1 meals",
        "Imported 1 days and 1 meals.",
        "Kept your app entries for: 2030-01-03",
    ]
