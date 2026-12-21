"""Create the first administrator (design §4.20, §10.3).

    python -m app.auth.bootstrap issue-token
    python -m app.auth.bootstrap claim --email you@example.edu --name "Your Name" --token <token>

``issue-token`` needs direct database access, prints a one-time token and
stores only its hash. ``claim`` exchanges it for an admin account exactly
once. The password is prompted for, or read from BOOTSTRAP_ADMIN_PASSWORD.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import hashlib
import os
import secrets
import sys
import uuid

from pydantic import TypeAdapter, EmailStr
from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert

from app.auth.security import hash_password
from app.db.engine import get_engine
from app.db.lifespan import shutdown_database, startup_database
from app.db.models import AuditLog, SystemBootstrapState, User


class BootstrapError(Exception):
    """The one-time bootstrap is not available."""


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def issue_token() -> str:
    token = secrets.token_urlsafe(32)
    statement = insert(SystemBootstrapState).values(id=1, bootstrap_token_hash=_digest(token))
    async with get_engine().begin() as conn:
        stored = await conn.scalar(statement.on_conflict_do_update(
            index_elements=["id"], set_={"bootstrap_token_hash": _digest(token)},
            where=SystemBootstrapState.claimed_at.is_(None),
        ).returning(SystemBootstrapState.id))
    if stored is None:
        raise BootstrapError("An administrator was already created.")
    return token


async def claim(email: str, name: str, token: str, password: str) -> uuid.UUID:
    email = TypeAdapter(EmailStr).validate_python(email)
    if not 10 <= len(password) <= 128:
        raise BootstrapError("The password must have 10 to 128 characters.")
    password_hash, user_id = hash_password(password), uuid.uuid4()
    async with get_engine().begin() as conn:
        claimed = await conn.scalar(
            update(SystemBootstrapState)
            .where(SystemBootstrapState.id == 1, SystemBootstrapState.claimed_at.is_(None),
                   SystemBootstrapState.bootstrap_token_hash == _digest(token))
            .values(bootstrap_token_hash=None, claimed_at=func.now(), claimed_by_email=email)
            .returning(SystemBootstrapState.id))
        if claimed is None:
            raise BootstrapError("The token is wrong or was already used.")
        await conn.execute(insert(User).values(
            id=user_id, email=email, role="admin", display_name=name,
            password_hash=password_hash, is_active=True))
        await conn.execute(insert(AuditLog).values(
            id=uuid.uuid4(), action="admin_bootstrapped", actor_id=user_id,
            target_type="user", target_id=user_id, details_json={}))
    return user_id


async def _main(args: argparse.Namespace) -> None:
    await startup_database()
    try:
        if args.command == "issue-token":
            print(await issue_token())
        else:
            password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD") or getpass.getpass("Password: ")
            await claim(args.email, args.name, args.token, password)
            print(f"Administrator {args.email} created.")
    finally:
        await shutdown_database()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create the first ReviewerLens administrator.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("issue-token")
    claim_parser = commands.add_parser("claim")
    for option in ("--email", "--name", "--token"):
        claim_parser.add_argument(option, required=True)
    try:
        asyncio.run(_main(parser.parse_args()))
    except (BootstrapError, ValueError) as error:
        sys.exit(f"Bootstrap failed: {error}")
