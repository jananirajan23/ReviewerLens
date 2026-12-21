"""
Phase 2 PR-1 — database infrastructure package.

This package introduces the async SQLAlchemy engine, session factory,
dependency injection helpers, and health check that Phase 2 PRs build
on top of.

It contains **no ORM models and no repositories** yet — those arrive in
later Phase 2 PRs. Phase 1 code paths do not import from this package.
"""
