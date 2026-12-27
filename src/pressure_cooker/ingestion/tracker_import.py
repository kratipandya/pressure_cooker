"""Import the Excel diet trackers into the database. Run with `make import`.

Every file is read and checked before the database changes, so a mistake in one
spreadsheet can't leave a half-finished import behind.
"""

import datetime as dt
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook
from sqlmodel import Session, col, delete, select

from pressure_cooker.config import get_settings
from pressure_cooker.db.models import DailyLog, MealLog
from pressure_cooker.db.session import get_engine

NUTRITION = ("Calories (kcal)", "Protein (g)", "Fibre (g)")
DAILY_HEADERS = {
    ("Date", *NUTRITION, "Comments (Recipe / Food)"),
    ("Date", *NUTRITION, "Notes"),
}
MEAL_HEADERS = ("Date", "Meal", "Food", *NUTRITION)
FOOTER_LABELS = {"", "AVERAGE", "TARGET RANGE"}


class TrackerError(Exception):
    """A problem in a spreadsheet that needs fixing by hand."""


@dataclass
class TrackerData:
    days: list[DailyLog] = field(default_factory=list)
    meals: list[MealLog] = field(default_factory=list)

    @property
    def rows(self) -> list[DailyLog | MealLog]:
        return [*self.days, *self.meals]


@dataclass
class ImportResult:
    days: int
    meals: int
    skipped_dates: list[dt.date]  # already logged in the app, so left alone


@dataclass
class Row:
    """One spreadsheet row that knows where it came from, for clear error messages."""

    where: str
    date: dt.date
    cells: tuple[object, ...]

    def text(self, index: int) -> str:
        value = self.cells[index]
        return "" if value is None else str(value).strip()

    def required_text(self, index: int, name: str) -> str:
        if not (text := self.text(index)):
            raise TrackerError(f"{self.where}: {name} is empty")
        return text

    def number(self, index: int, name: str) -> float | None:
        value = self.cells[index]
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
            raise TrackerError(f"{self.where}: {name} should be a number of 0 or more")
        return float(value)


def parse_date(value: object) -> dt.date | None:
    """Read "4 Sep 2026", or a real Excel date. Returns None for anything else."""
    if isinstance(value, dt.datetime):
        return value.date()
    try:
        return dt.datetime.strptime(str(value).strip(), "%d %b %Y").date()
    except ValueError:
        return None


def dated_rows(where: str, rows: Sequence[tuple[object, ...]]) -> Iterator[Row]:
    """Yield rows up to the footer. A mistyped date is an error, not the end of the data."""
    in_footer = False
    for number, cells in enumerate(rows, start=2):  # row 1 is the header
        row_where = f"{where}, row {number}"
        date = parse_date(cells[0])
        if date is None:
            label = "" if cells[0] is None else str(cells[0]).strip()
            is_blank_label_with_data = label == "" and any(cell is not None for cell in cells)
            if label not in FOOTER_LABELS or is_blank_label_with_data:
                raise TrackerError(f"{row_where}: can't read the date {label!r}")
            in_footer = True
        elif in_footer:
            raise TrackerError(f"{row_where}: found a day below the end of the table")
        else:
            yield Row(row_where, date, cells)


def read_tracker(path: Path) -> TrackerData:
    """Read one file. Sheets are recognised by their header row, not their name."""
    data = TrackerData()
    # Without data_only, formulas arrive as text and are rejected instead of read as empty.
    workbook = load_workbook(path)
    for sheet in workbook.worksheets:
        where = f"{path.name}, sheet {sheet.title!r}"
        header, *rows = sheet.iter_rows(values_only=True)
        if header in DAILY_HEADERS:
            for row in dated_rows(where, rows):
                data.days.append(
                    DailyLog(
                        date=row.date,
                        kcal=row.number(1, "Calories"),
                        protein_g=row.number(2, "Protein"),
                        fibre_g=row.number(3, "Fibre"),
                        raw_notes=row.text(4) or None,
                        closed=True,
                        source_file=path.name,
                    )
                )
        elif header == MEAL_HEADERS:
            for row in dated_rows(where, rows):
                data.meals.append(
                    MealLog(
                        date=row.date,
                        meal_type=row.required_text(1, "Meal").lower(),
                        raw_text=row.required_text(2, "Food"),
                        kcal=row.number(3, "Calories"),
                        protein_g=row.number(4, "Protein"),
                        fibre_g=row.number(5, "Fibre"),
                        source_file=path.name,
                    )
                )
        else:
            raise TrackerError(f"{where}: unknown columns {header}")
    return data


def read_all(folder: Path) -> TrackerData:
    """Read every tracker in the folder and check that no day appears twice."""
    # Excel creates "~$name.xlsx" lock files while a spreadsheet is open.
    paths = sorted(p for p in folder.glob("*.xlsx") if not p.name.startswith("~$"))
    if not paths:
        raise TrackerError(f"No .xlsx files in {folder}")

    data = TrackerData()
    for path in paths:
        tracker = read_tracker(path)
        data.days += tracker.days
        data.meals += tracker.meals

    seen: dict[dt.date, str | None] = {}
    for day in data.days:
        if day.date in seen:
            raise TrackerError(f"{day.date} is in {seen[day.date]} and again in {day.source_file}")
        seen[day.date] = day.source_file
    return data


def save(session: Session, data: TrackerData) -> ImportResult:
    """Replace earlier imports with `data`. Days with anything logged in the app stay as they are.

    Doesn't commit: the caller decides.
    """
    app_dates = {
        *session.exec(select(col(DailyLog.date)).where(col(DailyLog.source_file).is_(None))),
        *session.exec(select(col(MealLog.date)).where(col(MealLog.source_file).is_(None))),
    }
    for table in (DailyLog, MealLog):
        session.exec(
            delete(table).where(
                col(table.source_file).is_not(None), col(table.date).not_in(app_dates)
            )
        )
    days = [day for day in data.days if day.date not in app_dates]
    meals = [meal for meal in data.meals if meal.date not in app_dates]
    session.add_all([*days, *meals])
    session.flush()

    tracker_dates = {row.date for row in data.rows}
    return ImportResult(len(days), len(meals), sorted(app_dates & tracker_dates))


def describe(data: TrackerData) -> list[str]:
    """One line per file: how many days, which dates, how many meals."""
    lines = []
    for name in sorted({row.source_file or "" for row in data.rows}):
        dates = [day.date for day in data.days if day.source_file == name]
        meals = sum(meal.source_file == name for meal in data.meals)
        span = f"{min(dates)} to {max(dates)}" if dates else "no daily totals"
        lines.append(f"{name}: {len(dates)} days ({span}), {meals} meals")
    return lines


def main() -> None:
    try:
        data = read_all(get_settings().tracker_dir)
    except TrackerError as error:
        sys.exit(f"Nothing was imported. {error}")

    summary = describe(data)  # before saving: rows can't be read once their session closes
    with Session(get_engine()) as session:
        result = save(session, data)
        session.commit()

    print(*summary, sep="\n")
    print(f"Imported {result.days} days and {result.meals} meals.")
    if result.skipped_dates:
        print("Kept your app entries for:", ", ".join(map(str, result.skipped_dates)))


if __name__ == "__main__":
    main()
