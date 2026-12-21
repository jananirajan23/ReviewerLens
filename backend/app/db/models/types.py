"""
Phase 2 PR-2 — dialect-aware type helpers.

PostgreSQL carries the production schema (JSONB, CITEXT, ARRAY, INET,
BYTEA). SQLite is the test driver; it does not have those types.
The helpers here pick the right backend per dialect so one ORM
declaration serves both.
"""
from __future__ import annotations

from sqlalchemy import JSON, LargeBinary, String, Text
from sqlalchemy.dialects import postgresql
from sqlalchemy.types import TypeEngine


def jsonb_type() -> TypeEngine:
    """``JSONB`` on PostgreSQL, ``JSON`` elsewhere (SQLite/aiosqlite)."""
    return JSON().with_variant(postgresql.JSONB(), "postgresql")


def text_array_type() -> TypeEngine:
    """``text[]`` on PostgreSQL, ``JSON`` elsewhere.

    SQLite has no array type; tests that read this column should
    treat the value as a Python list in either case (SQLAlchemy's
    JSON type does the serialisation).
    """
    return JSON().with_variant(postgresql.ARRAY(Text()), "postgresql")


def citext_type() -> TypeEngine:
    """``citext`` on PostgreSQL, ``TEXT`` elsewhere.

    SQLite does not have citext; its ``TEXT`` is byte-comparable, so
    case-insensitive uniqueness is enforced at the app layer in tests.
    """
    return Text().with_variant(postgresql.CITEXT(), "postgresql")


def inet_type() -> TypeEngine:
    """``inet`` on PostgreSQL, ``TEXT`` elsewhere."""
    return String(45).with_variant(postgresql.INET(), "postgresql")


def bytea_type() -> TypeEngine:
    """``bytea`` on PostgreSQL, ``BLOB`` elsewhere.

    SQLAlchemy's ``LargeBinary`` emits ``BYTEA`` on PostgreSQL and
    ``BLOB`` on SQLite; this helper exists for consistency with the
    design wording.
    """
    return LargeBinary()
