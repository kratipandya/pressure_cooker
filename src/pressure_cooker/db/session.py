"""Database connection."""

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine
from sqlmodel import Session, create_engine

from pressure_cooker.config import get_settings


def make_engine(path: Path) -> Engine:
    """Connect to a SQLite file, creating its folder if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{path}")


@lru_cache
def get_engine() -> Engine:
    return make_engine(get_settings().database_path)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with Session(get_engine()) as session:
        yield session
