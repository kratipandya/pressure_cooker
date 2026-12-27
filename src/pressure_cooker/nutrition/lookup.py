"""Find a food by name: custom foods first, then Open Food Facts, then USDA.

Online results are saved, so the same search isn't sent twice. If a site is down,
the other sources still work.
"""

import datetime as dt
import logging
from collections.abc import Callable
from dataclasses import dataclass

import httpx
from pydantic import BaseModel
from sqlalchemy.dialects.sqlite import insert
from sqlmodel import Session, col, select

from pressure_cooker.db.models import FoodItem, FoodSearch, Nutrition
from pressure_cooker.nutrition.foods import Food
from pressure_cooker.nutrition.sources import custom_foods

logger = logging.getLogger(__name__)

KEEP_FOR = dt.timedelta(days=90)  # recipes on packs change, so look again after this


@dataclass
class OnlineSource:
    name: str
    search: Callable[[str], list[Food]]


class FoodMatches(BaseModel):
    foods: list[Food]  # best first; the caller picks one
    unavailable: list[str]  # sources that didn't answer


def clean_query(text: str) -> str:
    """Lowercase words only, so search symbols like * or : can't change the query."""
    return " ".join("".join(c if c.isalnum() else " " for c in text.lower()).split())


def _saved_foods(session: Session, search: FoodSearch) -> list[Food]:
    query = select(FoodItem).where(col(FoodItem.id).in_(search.food_ids))
    items = {item.id: item for item in session.exec(query)}
    return [
        Food.model_validate(
            {
                "name": item.name,
                "source": item.source,
                "source_id": item.source_id,
                "per_100g": Nutrition(**item.model_dump(include=set(Nutrition.model_fields))),
                "unit_grams": item.unit_grams,
            }
        )
        for item in (items[food_id] for food_id in search.food_ids)
    ]


def _save(session: Session, source: str, query: str, foods: list[Food], today: dt.date) -> None:
    """Add or update the foods and the search. Upserts, so two requests at once are fine."""
    food_ids = []
    for food in foods:
        values = {"name": food.name, "unit_grams": food.unit_grams, **food.per_100g.model_dump()}
        statement = (
            insert(FoodItem)
            .values(source=source, source_id=food.source_id, **values)
            .on_conflict_do_update(index_elements=["source", "source_id"], set_=values)
            .returning(col(FoodItem.id))
        )
        food_ids.append(session.scalars(statement).one())
    found = {"fetched_on": today, "food_ids": food_ids}
    session.execute(
        insert(FoodSearch)
        .values(source=source, query=query, **found)
        .on_conflict_do_update(index_elements=["source", "query"], set_=found)
    )


def _search_online(
    session: Session, source: OnlineSource, query: str, today: dt.date
) -> list[Food] | None:
    """Saved results if recent, otherwise fetch them. None if there's nothing to go on."""
    saved = session.exec(
        select(FoodSearch).where(FoodSearch.source == source.name, FoodSearch.query == query)
    ).one_or_none()
    if saved and today - saved.fetched_on < KEEP_FOR:
        return _saved_foods(session, saved)
    try:
        foods = source.search(query)
    except (httpx.HTTPError, ValueError, KeyError) as error:
        # Only the type: the message could contain the full request.
        logger.warning("%s search failed: %s", source.name, type(error).__name__)
        return _saved_foods(session, saved) if saved else None
    if foods:  # don't save "nothing found": it may be added tomorrow
        _save(session, source.name, query, foods, today)
    return foods


def find_foods(
    session: Session,
    custom: list[Food],
    sources: list[OnlineSource],
    text: str,
    today: dt.date | None = None,
) -> FoodMatches:
    """Everything that matches, best source first.

    An exact custom food is the only result. Custom foods without calories are left out,
    so the online databases can fill the gap.
    """
    query = clean_query(text)
    if not query:
        return FoodMatches(foods=[], unavailable=[])

    foods = [food for food in custom_foods.search(custom, query) if food.per_100g.kcal is not None]
    if len(foods) == 1 and custom_foods.words(foods[0].name) == custom_foods.words(query):
        return FoodMatches(foods=foods, unavailable=[])

    unavailable = []
    for source in sources:
        found = _search_online(session, source, query, today or dt.date.today())
        if found is None:
            unavailable.append(source.name)
        else:
            foods += found
    return FoodMatches(foods=foods, unavailable=unavailable)
