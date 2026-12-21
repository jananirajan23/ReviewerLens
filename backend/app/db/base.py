"""
Phase 2 PR-2 — SQLAlchemy declarative base.

The models under ``app.db.models.*`` all inherit from ``Base``; the
``Base.metadata`` is what Alembic's ``env.py`` targets and what tests
call ``create_all`` against.

PR-1 defined ``Base`` as a ``MappedAsDataclass``; PR-2 reverts that to
plain ``DeclarativeBase`` because the Phase 2 scaffold has many tables
with mixed-default columns, and the dataclass-ordering rules make the
declarations awkward with no real pay-off (the models are never
constructed positionally — the app and the tests use keyword arguments).
"""
from __future__ import annotations

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


# Stable naming convention so Alembic autogenerate produces predictable
# constraint names across PostgreSQL and SQLite (tests).
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base for Phase 2 ORM models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
