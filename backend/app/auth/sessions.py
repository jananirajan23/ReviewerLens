"""Refresh-token families: issue, atomic rotation, revocation (design §4.17)."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import new_refresh_token, token_digest
from app.auth.settings import platform_settings
from app.db.models import RefreshToken, User


class RefreshRejected(Exception):
    def __init__(self, error_code: str) -> None:
        super().__init__(error_code)
        self.error_code = error_code


def _add_token(
    session: AsyncSession, user_id: uuid.UUID, family_id: uuid.UUID, user_agent: str | None,
) -> tuple[uuid.UUID, str]:
    token = new_refresh_token()
    token_id = uuid.uuid4()
    session.add(RefreshToken(
        id=token_id, user_id=user_id, family_id=family_id,
        token_hash=token_digest(token),
        expires_at=func.now() + timedelta(seconds=platform_settings.refresh_token_ttl_sec),
        user_agent=(user_agent or "")[:256] or None,
    ))
    return token_id, token


async def open_session(session: AsyncSession, user: User, user_agent: str | None) -> str:
    """Start a new token family. The caller commits."""
    _, token = _add_token(session, user.id, uuid.uuid4(), user_agent)
    return token


async def rotate(
    session: AsyncSession, presented: str, user_agent: str | None,
) -> tuple[User, str]:
    """Exchange a refresh token for a new one in a single transaction.

    Exactly one concurrent caller wins the first UPDATE. ``replaced_by`` is
    filled in after the INSERT because its foreign key is checked immediately.
    Presenting an already used token revokes the whole family.
    """
    digest = token_digest(presented)
    claimed = (await session.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == digest,
               RefreshToken.revoked_at.is_(None),
               RefreshToken.expires_at > func.now())
        .values(revoked_at=func.now(), revocation_reason="rotated")
        .returning(RefreshToken.id, RefreshToken.user_id, RefreshToken.family_id)
        .execution_options(synchronize_session=False)
    )).one_or_none()

    if claimed is None:
        family_id = await session.scalar(
            select(RefreshToken.family_id).where(RefreshToken.token_hash == digest)
        )
        if family_id is None:
            await session.rollback()
            raise RefreshRejected("INVALID_REFRESH_TOKEN")
        await _revoke(session, RefreshToken.family_id == family_id, "family_reuse")
        await session.commit()
        raise RefreshRejected("TOKEN_FAMILY_COMPROMISED")

    user = await session.get(User, claimed.user_id)
    if user is None or not user.is_active:
        await _revoke(session, RefreshToken.user_id == claimed.user_id, "admin")
        await session.commit()
        raise RefreshRejected("ACCOUNT_DISABLED")

    new_id, token = _add_token(session, claimed.user_id, claimed.family_id, user_agent)
    await session.flush()
    await session.execute(
        update(RefreshToken).where(RefreshToken.id == claimed.id)
        .values(replaced_by=new_id).execution_options(synchronize_session=False)
    )
    await session.commit()
    return user, token


async def _revoke(session: AsyncSession, condition, reason: str) -> None:
    await session.execute(
        update(RefreshToken).where(condition, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=func.now(), revocation_reason=reason)
        .execution_options(synchronize_session=False)
    )


async def revoke_user(session: AsyncSession, user_id: uuid.UUID, reason: str) -> None:
    await _revoke(session, RefreshToken.user_id == user_id, reason)


async def revoke_token(session: AsyncSession, presented: str, reason: str) -> None:
    family = select(RefreshToken.family_id).where(
        RefreshToken.token_hash == token_digest(presented)
    ).scalar_subquery()
    await _revoke(session, RefreshToken.family_id == family, reason)
