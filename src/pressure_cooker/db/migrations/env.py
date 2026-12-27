"""Alembic runs this file for every migration command."""

from typing import Literal

from alembic import context
from sqlalchemy import Engine
from sqlmodel import SQLModel
from sqlmodel.sql.sqltypes import AutoString

from pressure_cooker.db import models  # noqa: F401  (registers the tables)
from pressure_cooker.db.session import get_engine


def render_item(type_: str, obj: object, _: object) -> str | Literal[False]:
    """Write SQLModel's text type as plain sa.String() in new migrations."""
    return "sa.String()" if type_ == "type" and isinstance(obj, AutoString) else False


# Tests pass their own engine, so they never touch the real database.
engine: Engine = context.config.attributes.get("engine") or get_engine()

with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=SQLModel.metadata,
        render_item=render_item,
        render_as_batch=True,  # SQLite can't alter most columns in place
    )
    with context.begin_transaction():
        context.run_migrations()
