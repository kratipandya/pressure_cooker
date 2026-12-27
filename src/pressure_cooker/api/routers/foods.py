"""Search for foods."""

from collections.abc import Iterator
from functools import partial
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Query
from sqlmodel import Session

from pressure_cooker import __version__
from pressure_cooker.config import Settings, get_settings
from pressure_cooker.db.session import get_session
from pressure_cooker.nutrition.lookup import FoodMatches, OnlineSource, find_foods
from pressure_cooker.nutrition.sources import open_food_facts, usda
from pressure_cooker.nutrition.sources.custom_foods import load_custom_foods

router = APIRouter(tags=["foods"])

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_online_sources(settings: SettingsDep) -> Iterator[list[OnlineSource]]:
    headers = {"User-Agent": f"pressure_cooker/{__version__} (personal recipe app)"}
    # The key goes in a header, not the URL, because URLs end up in logs.
    usda_headers = headers | {"X-Api-Key": settings.usda_api_key.get_secret_value()}
    with (
        httpx.Client(base_url=open_food_facts.URL, headers=headers, timeout=10) as off_client,
        httpx.Client(base_url=usda.URL, headers=usda_headers, timeout=10) as usda_client,
    ):
        yield [
            OnlineSource("off", partial(open_food_facts.search, off_client)),
            OnlineSource("usda", partial(usda.search, usda_client)),
        ]


@router.get("/foods")
def search_foods(
    query: Annotated[str, Query(min_length=1, max_length=100)],
    settings: SettingsDep,
    session: Annotated[Session, Depends(get_session)],
    sources: Annotated[list[OnlineSource], Depends(get_online_sources)],
) -> FoodMatches:
    """Your own foods first, then Open Food Facts, then USDA. Values are per 100 g."""
    custom = load_custom_foods(settings.custom_foods_path)
    matches = find_foods(session, custom, sources, query)
    session.commit()
    return matches
